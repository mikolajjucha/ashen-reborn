#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "ProceduralMeshComponent.h"
#include "StaticMeshResources.h"

DEFINE_LOG_CATEGORY_STATIC(LogAshenView, Log, All);

namespace Ashen {

// Continuous first-person hands/sword motion between imported poses.
//
// Apply() is called once per accepted sample, after the integrator has set
// the Hands actor's static mesh, world transform and hidden state.  When the
// pose changes to a close, topologically compatible pose, the previous and
// new geometries are interpolated vertex by vertex on a procedural mesh for
// a fraction of a second (Tick() advances the blend once per frame), so
// Idle/Step cycles glide instead of snapping.  Anything else - a different
// generation or map, a hidden actor, an incompatible mesh, or a fast cut
// such as an attack - restores the original static mesh immediately, so the
// sword is never deformed by a long morph and attack timing is untouched.
class FViewAnimation {
 struct FSection {
  int32 MaterialIndex = 0;
  TArray<int32> Vertices;   // Global vertex indices, in blend-base order.
  TArray<int32> Triangles;  // Indices into Vertices.
 };
 struct FSnapshot {
  TArray<FVector> Positions;
  TArray<FVector> Normals;
  TArray<FProcMeshTangent> Tangents;
  TArray<FVector2D> UV0;
  TArray<FSection> Sections;
  bool bValid = false;
 };
 struct FPair {
  TArray<int32> ToVertex;  // Blend-base vertex -> target vertex.
  bool bCompatible = false;
  bool bResolved = false;
 };

 // Blend lengths follow the bridge's own pose cadence: Idle advances
 // every 325 ms, Step every 110 ms, and a blend spans about 60% of it.
 static constexpr double IdleBlendSeconds = 0.195;
 static constexpr double StepBlendSeconds = 0.066;
 static constexpr float MaxMeanMoveCm = 10.f;
 static constexpr float MaxVertexMoveCm = 30.f;

 enum class EFallback : uint32 {
  Cut = 1,          // Generation/map change, hidden hands, or no mesh.
  MissingGeometry = 2,
  PoseFamily = 4,   // Not neighbouring ArmsIdle/ArmsStep frames.
  Topology = 8,     // No safe per-section triangle correspondence.
  FastCut = 16,     // Neighbouring frames still move too far to morph.
  NoComponent = 32,
 };

 TWeakObjectPtr<AStaticMeshActor> HandsActor;
 TWeakObjectPtr<UProceduralMeshComponent> BlendMesh;
 TWeakObjectPtr<UStaticMesh> CurrentMesh;
 TWeakObjectPtr<UStaticMesh> BaseMesh;
 TWeakObjectPtr<UStaticMesh> TargetMesh;
 uint32 ActiveGeneration = MAX_uint32;
 uint32 ActiveMap = MAX_uint32;
 bool bBlending = false;
 bool bSectionsBuilt = false;
 double BlendStartSeconds = 0.0;
 double BlendDurationSeconds = StepBlendSeconds;
 FSnapshot From;
 TArray<int32> ToVertex;
 TMap<TWeakObjectPtr<UStaticMesh>, FSnapshot> Snapshots;
 TMap<uint64, FPair> Pairs;
 // Reused every Tick, so a running blend allocates nothing per frame.
 TArray<FVector> ScratchPositions;
 TArray<FVector> ScratchNormals;
 TArray<FVector2D> ScratchUV;
 TArray<FProcMeshTangent> ScratchTangents;
 bool bLoggedBlend = false;
 bool bGenericBlend = false;
 uint32 LoggedFallbacks = 0;

 void LogFallback(EFallback Reason, const TCHAR* Detail) {
  const uint32 Bit = uint32(Reason);
  if (LoggedFallbacks & Bit) return;
  LoggedFallbacks |= Bit;
  UE_LOG(LogAshenView, Log, TEXT("FViewAnimation fallback reason=%u %s"), Bit, Detail);
 }

 static uint64 PairKey(const UStaticMesh* A, const UStaticMesh* B) {
  return (uint64(GetTypeHash(A)) << 32) | uint64(GetTypeHash(B));
 }

 static bool Extract(UStaticMesh* Mesh, FSnapshot& Out) {
  if (!Mesh) return false;
  const FStaticMeshRenderData* RenderData = Mesh->GetRenderData();
  if (!RenderData || RenderData->LODResources.IsEmpty()) return false;
  const FStaticMeshLODResources& Lod = RenderData->LODResources[0];
  const FPositionVertexBuffer& Positions = Lod.VertexBuffers.PositionVertexBuffer;
  const FStaticMeshVertexBuffer& Vertices = Lod.VertexBuffers.StaticMeshVertexBuffer;
  const uint32 Count = Positions.GetNumVertices();
  // No CPU-side buffer means no safe morph: fall back before touching it.
  if (Count == 0 || Positions.GetVertexData() == nullptr
      || Vertices.GetNumVertices() != Count || Vertices.GetTangentData() == nullptr
      || Vertices.GetNumTexCoords() == 0 || Vertices.GetTexCoordData() == nullptr
      || Lod.Sections.IsEmpty())
   return false;
  const FIndexArrayView Indices = Lod.IndexBuffer.GetArrayView();
  if (Indices.Num() == 0) return false;

  Out = FSnapshot();
  Out.Positions.SetNum(Count);
  Out.Normals.SetNum(Count);
  Out.Tangents.SetNum(Count);
  Out.UV0.SetNum(Count);
  for (uint32 I = 0; I < Count; ++I) {
   const FVector Position = FVector(Positions.VertexPosition(I));
   if (!Position.ContainsNaN()) Out.Positions[I] = Position;
   else return false;
   const FVector4f Normal = Vertices.VertexTangentZ(I);
   Out.Normals[I] = FVector(Normal.X, Normal.Y, Normal.Z).GetSafeNormal();
   const FVector4f Tangent = Vertices.VertexTangentX(I);
   Out.Tangents[I] = FProcMeshTangent(FVector(Tangent.X, Tangent.Y, Tangent.Z), Normal.W < 0.f);
   const FVector2f Uv = Vertices.GetVertexUV(I, 0);
   Out.UV0[I] = FVector2D(Uv.X, Uv.Y);
  }
  for (const FStaticMeshSection& Source : Lod.Sections) {
   if (Source.NumTriangles == 0) continue;
   // A section must lie completely inside the index and vertex buffers.
   const uint32 First = Source.FirstIndex;
   const uint32 Last = First + Source.NumTriangles * 3;
   if (First >= uint32(Indices.Num()) || Last > uint32(Indices.Num())
       || Source.MinVertexIndex > Source.MaxVertexIndex
       || Source.MaxVertexIndex >= Count)
    return false;
   FSection& Section = Out.Sections.AddDefaulted_GetRef();
   Section.MaterialIndex = Source.MaterialIndex;
   TMap<int32, int32> Local;
   for (uint32 I = First; I < Last; ++I) {
    const int32 Global = int32(Indices[int32(I)]);
    if (!Out.Positions.IsValidIndex(Global)) return false;
    if (const int32* Found = Local.Find(Global)) {
     Section.Triangles.Add(*Found);
    } else {
     Section.Triangles.Add(Section.Vertices.Num());
     Local.Add(Global, Section.Vertices.Add(Global));
    }
   }
   if (Section.Triangles.IsEmpty()) { Out.Sections.Pop(); }
  }
  Out.bValid = !Out.Sections.IsEmpty();
  return Out.bValid;
 }

 const FSnapshot* Snapshot(UStaticMesh* Mesh) {
  const TWeakObjectPtr<UStaticMesh> Key(Mesh);
  if (const FSnapshot* Found = Snapshots.Find(Key)) return Found;
  FSnapshot Fresh;
  if (!Extract(Mesh, Fresh)) return nullptr;
  return &Snapshots.Add(Key, MoveTemp(Fresh));
 }

 static uint64 UvKey(const FVector2D& Uv) {
  return (uint64(int64(FMath::RoundToInt(Uv.X * 4096.f)) + 65536) << 32)
       | uint64(uint32(FMath::RoundToInt(Uv.Y * 4096.f)) + 131072);
 }

 // Neighbour relations exist for the channel ArmsIdle/ArmsStep families
 // (exporter numbers step by 8 resp. 3 over 13 resp. 9 frames, wrapping
 // 096->000 and 024->000) and for the sequentially numbered L00Combat /
 // L00Fight hands clips.  Any other name (ArmsStrike, ArmsKick channel
 // poses, guard bodies) is a hard cut, never a morph.
 static bool ParsePose(UStaticMesh* Mesh, FString& Family, int32& Frame) {
  Family.Reset();
  Frame = INDEX_NONE;
  if (!Mesh) return false;
  const FString Name = Mesh->GetName();
  int32 Start = Name.Len();
  while (Start > 0 && FChar::IsDigit(Name[Start - 1])) --Start;
  if (Start == Name.Len() || Start == 0) return false;
  Family = Name.Left(Start);
  const int32 Number = FCString::Atoi(*Name.Mid(Start));
  struct FFamilyInfo { const TCHAR* Prefix; int32 Stride; int32 Frames; };
  for (const FFamilyInfo& Info : {FFamilyInfo{TEXT("ArmsIdle"), 8, 13},
                                  FFamilyInfo{TEXT("ArmsStep"), 3, 9}}) {
   if (Family != Info.Prefix) continue;
   if (Number % Info.Stride != 0 || Number / Info.Stride >= Info.Frames) return false;
   Frame = Number / Info.Stride;
   return true;
  }
  static const TCHAR* ClipFamilies[] = {
   TEXT("ArmsRest"), TEXT("ArmsWalk"), TEXT("ArmsImpale"),
   TEXT("ArmsCharge"), TEXT("ArmsSlash"), TEXT("ArmsQuick"),
   TEXT("ArmsKick"), TEXT("ArmsBlock"), TEXT("ArmsUnarmed")};
  for (const TCHAR* Prefix : ClipFamilies) {
   if (Family == Prefix) { Frame = Number; return true; }
  }
  Family.Reset();
  return false;
 }

 // Generic numbered clip frames (for example rest000 -> rest001) share a
 // stem and step by one; used only for the short fight/combat blends, with
 // the same topology and distance gates as the Arms families.
 static bool ParseGenericPose(UStaticMesh* Mesh, FString& Family, int32& Frame) {
  Family.Reset();
  Frame = INDEX_NONE;
  if (!Mesh) return false;
  const FString Name = Mesh->GetName();
  int32 End = Name.Len();
  int32 Start = End;
  while (Start > 0 && FChar::IsDigit(Name[Start - 1])) --Start;
  if (Start == End || Start == 0) return false;
  Family = Name.Left(Start);
  Frame = FCString::Atoi(*Name.Mid(Start, End - Start));
  return true;
 }

 bool IsNeighbourTransition(UStaticMesh* FromMesh, UStaticMesh* ToMesh, FString& Family) {
  FString FromFamily, ToFamily;
  int32 FromFrame = INDEX_NONE, ToFrame = INDEX_NONE;
  if (!ParsePose(FromMesh, FromFamily, FromFrame) || !ParsePose(ToMesh, ToFamily, ToFrame))
   return false;
  if (FromFamily != ToFamily || FromFrame == ToFrame) return false;
  Family = FromFamily;
  if (FMath::Abs(FromFrame - ToFrame) == 1) return true;
  if (Family == TEXT("ArmsIdle") || Family == TEXT("ArmsStep")) {
   const int32 Frames = Family == TEXT("ArmsIdle") ? 13 : 9;
   return (FromFrame == Frames - 1 && ToFrame == 0)
       || (FromFrame == 0 && ToFrame == Frames - 1);
  }
  // Sequential clips loop from their last numbered frame back to zero.
  return ToFrame == 0 && FromFrame >= 2;
 }

 // Vertex order may differ between imported poses, and a vertex on a UV
 // seam exists once per section.  Correspondence is therefore proven per
 // section through the triangles themselves: a base triangle may only map
 // to a target triangle of the same section whose three corners carry the
 // same UV0 signatures, and corner mapping must stay one-to-one and
 // consistent across every triangle sharing a vertex.
 bool BuildPair(const FSnapshot& Base, const FSnapshot& Target, FPair& Out) {
  Out = FPair();
  Out.bResolved = true;
  if (!Base.bValid || !Target.bValid
      || Base.Positions.Num() != Target.Positions.Num()
      || Base.Sections.Num() != Target.Sections.Num())
   return false;
  Out.ToVertex.Init(INDEX_NONE, Base.Positions.Num());
  TArray<int32> Inverse;
  Inverse.Init(INDEX_NONE, Target.Positions.Num());
  TArray<bool> Referenced;
  Referenced.Init(false, Base.Positions.Num());

  for (int32 S = 0; S < Base.Sections.Num(); ++S) {
   const FSection& BaseSection = Base.Sections[S];
   const FSection& TargetSection = Target.Sections[S];
   if (BaseSection.MaterialIndex != TargetSection.MaterialIndex
       || BaseSection.Triangles.Num() != TargetSection.Triangles.Num()
       || BaseSection.Triangles.Num() % 3 != 0)
    return false;
   for (const int32 Vertex : BaseSection.Vertices) {
    if (!Referenced.IsValidIndex(Vertex)) return false;
    Referenced[Vertex] = true;
   }

   auto GlobalTri = [](const FSection& Section, const FSnapshot& Snap, int32 Tri) {
    TArray<int32> Corners;
    for (int32 C = 0; C < 3; ++C) {
     const int32 Local = Section.Triangles[Tri * 3 + C];
     Corners.Add(Section.Vertices.IsValidIndex(Local) ? Section.Vertices[Local] : INDEX_NONE);
    }
    (void)Snap;
    return Corners;
   };
   auto Signature = [this](const FSnapshot& Snap, const TArray<int32>& Corners) {
    TArray<uint64> Keys;
    for (const int32 Corner : Corners) Keys.Add(UvKey(Snap.UV0[Corner]));
    Keys.Sort();
    return Keys;
   };

   TMap<TArray<uint64>, TArray<int32>> TargetTris;
   const int32 TriCount = TargetSection.Triangles.Num() / 3;
   for (int32 T = 0; T < TriCount; ++T)
    TargetTris.FindOrAdd(Signature(Target, GlobalTri(TargetSection, Target, T))).Add(T);
   TArray<bool> UsedTri;
   UsedTri.Init(false, TriCount);

   for (int32 T = 0; T < TriCount; ++T) {
    const TArray<int32> BaseCorners = GlobalTri(BaseSection, Base, T);
    if (BaseCorners.Contains(INDEX_NONE)) return false;
    const TArray<int32>* Candidates = TargetTris.Find(Signature(Base, BaseCorners));
    if (!Candidates) return false;
    // Among triangles with identical corner signatures, keep the one
    // whose corners sit closest to the base corners.
    int32 BestTri = INDEX_NONE;
    float BestScore = TNumericLimits<float>::Max();
    TArray<int32> BestCorners;
    for (const int32 Candidate : *Candidates) {
     if (UsedTri[Candidate]) continue;
     const TArray<int32> TargetCorners = GlobalTri(TargetSection, Target, Candidate);
     if (TargetCorners.Contains(INDEX_NONE)) continue;
     TArray<int32> Matched;
     Matched.Init(INDEX_NONE, 3);
     TArray<bool> Taken;
     Taken.Init(false, 3);
     float Score = 0.f;
     bool bOk = true;
     for (int32 C = 0; C < 3 && bOk; ++C) {
      float CornerBest = TNumericLimits<float>::Max();
      for (int32 K = 0; K < 3; ++K) {
       if (Taken[K] || UvKey(Target.UV0[TargetCorners[K]]) != UvKey(Base.UV0[BaseCorners[C]]))
        continue;
       const float Distance = FVector::DistSquared(
           Base.Positions[BaseCorners[C]], Target.Positions[TargetCorners[K]]);
       if (Distance < CornerBest) { CornerBest = Distance; Matched[C] = K; }
      }
      if (Matched[C] == INDEX_NONE) { bOk = false; break; }
      Taken[Matched[C]] = true;
      Score += CornerBest;
     }
     if (bOk && Score < BestScore) {
      BestScore = Score;
      BestTri = Candidate;
      BestCorners = Matched;
     }
    }
    if (BestTri == INDEX_NONE) return false;
    UsedTri[BestTri] = true;
    const TArray<int32> TargetCorners = GlobalTri(TargetSection, Target, BestTri);
    for (int32 C = 0; C < 3; ++C) {
     const int32 BaseVertex = BaseCorners[C];
     const int32 TargetVertex = TargetCorners[BestCorners[C]];
     if ((Out.ToVertex[BaseVertex] != INDEX_NONE && Out.ToVertex[BaseVertex] != TargetVertex)
         || (Inverse[TargetVertex] != INDEX_NONE && Inverse[TargetVertex] != BaseVertex))
      return false;
     Out.ToVertex[BaseVertex] = TargetVertex;
     Inverse[TargetVertex] = BaseVertex;
     Referenced[BaseVertex] = true;
    }
   }
  }
  for (int32 I = 0; I < Referenced.Num(); ++I)
   if (Referenced[I] && Out.ToVertex[I] == INDEX_NONE) return false;
  Out.bCompatible = true;
  return true;
 }

 UProceduralMeshComponent* EnsureBlendMesh(AStaticMeshActor* Hands) {
  if (auto* Existing = BlendMesh.Get()) {
   if (Existing->GetOwner() == Hands) return Existing;
   Existing->DestroyComponent();
   BlendMesh.Reset();
  }
  auto* Procedural = NewObject<UProceduralMeshComponent>(Hands);
  if (!Procedural) return nullptr;
  Procedural->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  Procedural->SetCastShadow(false);
  Procedural->SetVisibility(false);
  Procedural->RegisterComponent();
  Procedural->AttachToComponent(Hands->GetRootComponent(),
                                FAttachmentTransformRules::SnapToTargetIncludingScale);
  Procedural->SetRelativeTransform(FTransform::Identity);
  BlendMesh = Procedural;
  return Procedural;
 }

 void ShowOriginal() {
  bBlending = false;
  TargetMesh.Reset();
  if (auto* Procedural = BlendMesh.Get()) {
   // Clearing sections forces an UpdateCollision and a render-state
   // rebuild, so only pay for it when a blend actually built sections;
   // hidden hands hit this path on every sample.
   if (bSectionsBuilt) {
    Procedural->ClearAllMeshSections();
    bSectionsBuilt = false;
   }
   if (Procedural->IsVisible()) Procedural->SetVisibility(false);
  }
  if (auto* Hands = HandsActor.Get())
   if (auto* Static = Hands->GetStaticMeshComponent())
    if (!Static->IsVisible()) Static->SetVisibility(true);
 }

 void WriteSections(float Alpha) {
  auto* Hands = HandsActor.Get();
  auto* Procedural = BlendMesh.Get();
  const FSnapshot* Target = TargetMesh.IsValid() ? Snapshot(TargetMesh.Get()) : nullptr;
  if (!Hands || !Procedural || !Target || !From.bValid) return;
  auto* Static = Hands->GetStaticMeshComponent();
  const float Smooth = Alpha * Alpha * (3.f - 2.f * Alpha);
  static const TArray<FColor> NoColors;
  for (int32 S = 0; S < From.Sections.Num(); ++S) {
   const FSection& Section = From.Sections[S];
   // Member scratch arrays keep their capacity between frames.
   ScratchPositions.SetNum(Section.Vertices.Num());
   ScratchNormals.SetNum(Section.Vertices.Num());
   ScratchUV.SetNum(Section.Vertices.Num());
   ScratchTangents.SetNum(Section.Vertices.Num());
   for (int32 I = 0; I < Section.Vertices.Num(); ++I) {
    const int32 Global = Section.Vertices[I];
    const int32 Match = ToVertex.IsValidIndex(Global) ? ToVertex[Global] : Global;
    ScratchPositions[I] = FMath::Lerp(From.Positions[Global], Target->Positions[Match], Smooth);
    ScratchNormals[I] = FMath::Lerp(From.Normals[Global], Target->Normals[Match], Smooth).GetSafeNormal();
    ScratchTangents[I] = FProcMeshTangent(
        FMath::Lerp(From.Tangents[Global].TangentX, Target->Tangents[Match].TangentX, Smooth).GetSafeNormal(),
        From.Tangents[Global].bFlipTangentY);
    ScratchUV[I] = From.UV0[Global];
   }
   if (Smooth <= 0.f) {
    Procedural->CreateMeshSection(S, ScratchPositions, Section.Triangles, ScratchNormals, ScratchUV,
                                  NoColors, ScratchTangents, false);
    bSectionsBuilt = true;
    if (Static) Procedural->SetMaterial(S, Static->GetMaterial(Section.MaterialIndex));
   } else {
    Procedural->UpdateMeshSection(S, ScratchPositions, ScratchNormals, ScratchUV, NoColors, ScratchTangents);
   }
  }
 }

public:
 bool IsBlending() const { return bBlending; }

 void Apply(AStaticMeshActor* Hands, uint32 Generation, uint32 MapId) {
  if (!Hands || !Hands->GetStaticMeshComponent()) { ShowOriginal(); return; }
  if (HandsActor.Get() != Hands) {
   ShowOriginal();
   HandsActor = Hands;
   CurrentMesh.Reset();
  }
  auto* Static = Hands->GetStaticMeshComponent();
  UStaticMesh* Mesh = Static->GetStaticMesh();

  // A new generation (F9) or map is a hard cut: never morph across it, and
  // never leave a stale blended mesh standing in for the original.
  if (Generation != ActiveGeneration || MapId != ActiveMap) {
   ActiveGeneration = Generation;
   ActiveMap = MapId;
   LogFallback(EFallback::Cut, TEXT("generation or map change"));
   ShowOriginal();
   CurrentMesh = Mesh;
   return;
  }
  // If Tick() was not called for a long while (a mode that only applies
  // samples), never leave a stale blend standing: finish it at once.
  if (bBlending && FPlatformTime::Seconds() - BlendStartSeconds > BlendDurationSeconds * 4.0) {
   CurrentMesh = TargetMesh;
   ShowOriginal();
  }
  if (!Mesh) { LogFallback(EFallback::Cut, TEXT("no hands mesh")); ShowOriginal(); CurrentMesh.Reset(); return; }
  if (Hands->IsHidden()) {
   // Hidden hands must not keep a ghost blend for when they reappear.
   LogFallback(EFallback::Cut, TEXT("hands hidden"));
   ShowOriginal();
   CurrentMesh = Mesh;
   return;
  }
  if (bBlending && TargetMesh.Get() == Mesh) return;
  if (!bBlending && CurrentMesh.Get() == Mesh) return;

  // Only neighbouring frames of one ArmsIdle/ArmsStep family may morph.
  // Idle->Step, attack, block and kick frames are hard cuts even when two
  // of their poses happen to sit inside the distance thresholds, so a
  // strike is never delayed by a blend.
  FString BlendFamily;
  bGenericBlend = false;
  UStaticMesh* DisplayedMesh = bBlending ? TargetMesh.Get() : CurrentMesh.Get();
  if (DisplayedMesh && !IsNeighbourTransition(DisplayedMesh, Mesh, BlendFamily)) {
   FString FromFamily, ToFamily;
   int32 FromFrame = INDEX_NONE, ToFrame = INDEX_NONE;
   if (ParseGenericPose(DisplayedMesh, FromFamily, FromFrame)
       && ParseGenericPose(Mesh, ToFamily, ToFrame)
       && FromFamily == ToFamily && FromFamily != TEXT("ArmsIdle") && FromFamily != TEXT("ArmsStep")
       && FMath::Abs(FromFrame - ToFrame) == 1) {
    BlendFamily = FromFamily;
    bGenericBlend = true;
   } else {
    LogFallback(EFallback::PoseFamily, TEXT("not neighbouring ArmsIdle/ArmsStep frames"));
    ShowOriginal();
    CurrentMesh = Mesh;
    return;
   }
  }

  // Start (or chain) a blend from the currently displayed geometry, which
  // stays in the blend base's vertex order for the whole transition.
  if (!bBlending) {
   if (!CurrentMesh.IsValid()) { CurrentMesh = Mesh; return; }
   const FSnapshot* Base = Snapshot(CurrentMesh.Get());
   if (!Base) { LogFallback(EFallback::MissingGeometry, TEXT("current pose has no CPU geometry")); CurrentMesh = Mesh; return; }
   BaseMesh = CurrentMesh;
   From = *Base;
  } else {
   const float Alpha = float(FMath::Clamp(
       (FPlatformTime::Seconds() - BlendStartSeconds) / BlendDurationSeconds, 0.0, 1.0));
   const FSnapshot* Previous = Snapshot(TargetMesh.Get());
   if (!Previous) { LogFallback(EFallback::MissingGeometry, TEXT("previous pose has no CPU geometry")); ShowOriginal(); CurrentMesh = Mesh; return; }
   FSnapshot Chained = From;
   for (int32 I = 0; I < From.Positions.Num(); ++I) {
    // Vertices no section references may stay unmapped after BuildPair;
    // keep the displayed value instead of indexing with INDEX_NONE.
    const int32 Match = ToVertex.IsValidIndex(I) ? ToVertex[I] : INDEX_NONE;
    if (Match == INDEX_NONE || !Previous->Positions.IsValidIndex(Match)
        || !Previous->Normals.IsValidIndex(Match))
     continue;
    Chained.Positions[I] = FMath::Lerp(From.Positions[I], Previous->Positions[Match], Alpha);
    Chained.Normals[I] = FMath::Lerp(From.Normals[I], Previous->Normals[Match], Alpha).GetSafeNormal();
   }
   From = MoveTemp(Chained);
  }

  const FSnapshot* Target = Snapshot(Mesh);
  if (!Target || !BaseMesh.IsValid()) { LogFallback(EFallback::MissingGeometry, TEXT("target pose has no CPU geometry")); ShowOriginal(); CurrentMesh = Mesh; return; }
  const FSnapshot* Base = Snapshot(BaseMesh.Get());
  if (!Base) { LogFallback(EFallback::MissingGeometry, TEXT("base pose has no CPU geometry")); ShowOriginal(); CurrentMesh = Mesh; return; }

  FPair& Pair = Pairs.FindOrAdd(PairKey(BaseMesh.Get(), Mesh));
  if (!Pair.bResolved) BuildPair(*Base, *Target, Pair);
  if (!Pair.bCompatible) { LogFallback(EFallback::Topology, TEXT("no per-section triangle correspondence")); ShowOriginal(); CurrentMesh = Mesh; return; }

  // Only close poses may morph.  A large per-vertex move is a fast cut
  // (attack, block, kick): display the original at once rather than
  // deforming the blade on a long linear path.
  double TotalMove = 0.0;
  float MaxMove = 0.f;
  int32 MappedCount = 0;
  for (int32 I = 0; I < From.Positions.Num(); ++I) {
   const int32 Match = Pair.ToVertex.IsValidIndex(I) ? Pair.ToVertex[I] : INDEX_NONE;
   if (Match == INDEX_NONE) continue;
   const float Move = FVector::Dist(From.Positions[I], Target->Positions[Match]);
   TotalMove += Move;
   MaxMove = FMath::Max(MaxMove, Move);
   ++MappedCount;
  }
  const float MeanMove = MappedCount == 0 ? 0.f
      : float(TotalMove / MappedCount);
  if (MaxMove > MaxVertexMoveCm || MeanMove > MaxMeanMoveCm) {
   LogFallback(EFallback::FastCut, TEXT("neighbouring frames move too far to morph"));
   ShowOriginal();
   CurrentMesh = Mesh;
   return;
  }

  if (!EnsureBlendMesh(Hands)) { LogFallback(EFallback::NoComponent, TEXT("procedural mesh component unavailable")); ShowOriginal(); CurrentMesh = Mesh; return; }
  ToVertex = Pair.ToVertex;
  TargetMesh = Mesh;
  BlendDurationSeconds = bGenericBlend ? 0.055 : (BlendFamily == TEXT("ArmsIdle") ? IdleBlendSeconds : StepBlendSeconds);
  BlendStartSeconds = FPlatformTime::Seconds();
  bBlending = true;
  WriteSections(0.f);
  if (!bLoggedBlend) {
   bLoggedBlend = true;
   UE_LOG(LogAshenView, Log, TEXT("FViewAnimation blend %s -> %s family=%s duration=%.3fs"),
          DisplayedMesh ? *DisplayedMesh->GetName() : TEXT("?"), *Mesh->GetName(),
          *BlendFamily, BlendDurationSeconds);
  }
  if (auto* Procedural = BlendMesh.Get()) Procedural->SetVisibility(true);
  Static->SetVisibility(false);
 }

 void Tick() {
  if (!bBlending) return;
  auto* Hands = HandsActor.Get();
  if (!Hands || Hands->IsHidden() || !TargetMesh.IsValid()) { ShowOriginal(); return; }
  const double Alpha = (FPlatformTime::Seconds() - BlendStartSeconds) / BlendDurationSeconds;
  if (Alpha >= 1.0) {
   CurrentMesh = TargetMesh;
   ShowOriginal();
   return;
  }
  WriteSections(float(FMath::Max(Alpha, 0.0)));
 }

 void Reset() {
  ShowOriginal();
  if (auto* Procedural = BlendMesh.Get()) Procedural->DestroyComponent();
  BlendMesh.Reset();
  HandsActor.Reset();
  CurrentMesh.Reset();
  BaseMesh.Reset();
  ActiveGeneration = MAX_uint32;
  ActiveMap = MAX_uint32;
  From = FSnapshot();
  ToVertex.Reset();
  Snapshots.Reset();
  Pairs.Reset();
  bSectionsBuilt = false;
  bLoggedBlend = false;
  bGenericBlend = false;
  LoggedFallbacks = 0;
 }
};

} // namespace Ashen
