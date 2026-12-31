#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Materials/MaterialInterface.h"
#include "ProceduralMeshComponent.h"
#include "StaticMeshResources.h"

namespace Ashen {

// Samples a clip at exact source timing (Elapsed * Fps) and returns the
// bracketing frames (OutA, OutB) plus linear interpolation weight OutAlpha
// in [0, 1). Source duration is never stretched or compressed.
inline int32 AshenSampleClipFrames(
 const TArray<TStrongObjectPtr<UStaticMesh>>& Frames,
 float Fps,
 double Elapsed,
 bool Loop,
 UStaticMesh*& OutA,
 UStaticMesh*& OutB,
 float& OutAlpha) {
 OutA = nullptr;
 OutB = nullptr;
 OutAlpha = 0.f;
 const int32 Count = Frames.Num();
 if (Count <= 0) return INDEX_NONE;
 if (Count == 1) {
  OutA = Frames[0].Get();
  OutB = OutA;
  return 0;
 }
 const double Rate = double(FMath::Clamp(Fps, 1.f, 120.f));
 double Pos = Elapsed * Rate;
 if (Loop) {
  const double Span = double(Count);
  Pos -= FMath::FloorToDouble(Pos / Span) * Span;
  const int32 IdxA = FMath::Clamp(int32(FMath::FloorToDouble(Pos)), 0, Count - 1);
  const int32 IdxB = (IdxA + 1) % Count;
  OutA = Frames[IdxA].Get();
  OutB = Frames[IdxB].Get();
  OutAlpha = float(FMath::Clamp(Pos - double(IdxA), 0.0, 1.0));
  return IdxA;
 }
 const double Last = double(Count - 1);
 Pos = FMath::Clamp(Pos, 0.0, Last);
 const int32 IdxA = FMath::Clamp(int32(FMath::FloorToDouble(Pos)), 0, Count - 1);
 const int32 IdxB = FMath::Min(IdxA + 1, Count - 1);
 OutA = Frames[IdxA].Get();
 OutB = Frames[IdxB].Get();
 OutAlpha = (IdxB == IdxA) ? 0.f : float(FMath::Clamp(Pos - double(IdxA), 0.0, 1.0));
 return IdxA;
}

// Samples a looping clip by continuous phase in cycles (0..1 per full cycle).
inline int32 AshenSamplePhaseFrames(
 const TArray<TStrongObjectPtr<UStaticMesh>>& Frames,
 double PhaseCycles,
 UStaticMesh*& OutA,
 UStaticMesh*& OutB,
 float& OutAlpha) {
 OutA = nullptr;
 OutB = nullptr;
 OutAlpha = 0.f;
 const int32 Count = Frames.Num();
 if (Count <= 0) return INDEX_NONE;
 if (Count == 1) {
  OutA = Frames[0].Get();
  OutB = OutA;
  return 0;
 }
 const double Span = double(Count);
 double Pos = PhaseCycles * Span;
 Pos -= FMath::FloorToDouble(Pos / Span) * Span;
 const int32 IdxA = FMath::Clamp(int32(FMath::FloorToDouble(Pos)), 0, Count - 1);
 const int32 IdxB = (IdxA + 1) % Count;
 OutA = Frames[IdxA].Get();
 OutB = Frames[IdxB].Get();
 OutAlpha = float(FMath::Clamp(Pos - double(IdxA), 0.0, 1.0));
 return IdxA;
}

struct FNpcMeshPairKey {
 TWeakObjectPtr<UStaticMesh> A;
 TWeakObjectPtr<UStaticMesh> B;
 bool operator==(const FNpcMeshPairKey& Other) const { return A == Other.A && B == Other.B; }
};
inline uint32 GetTypeHash(const FNpcMeshPairKey& Key) {
 return HashCombine(GetTypeHash(Key.A), GetTypeHash(Key.B));
}

// Shared CPU snapshot and vertex-correspondence cache for NPC clip morphing.
// Only topologically compatible neighbouring frames within safe per-vertex
// motion bounds are interpolated; anything else falls back to the static mesh.
class FNpcMorphCache {
public:
 struct FSection {
  int32 MaterialIndex = 0;
  TArray<int32> Vertices;
  TArray<int32> Triangles;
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
  TArray<int32> ToVertex;
  bool bIdentity = false;
  bool bCompatible = false;
  bool bResolved = false;
 };

private:
 // Motion bounds scaled for full-body NPC clips (including held weapon swing).
 static constexpr float MaxMeanMoveCm = 28.f;
 static constexpr float MaxVertexMoveCm = 95.f;

 TMap<TWeakObjectPtr<UStaticMesh>, FSnapshot> Snapshots;
 TMap<FNpcMeshPairKey, FPair> Pairs;

 static uint64 UvKey(const FVector2D& Uv) {
  return (uint64(int64(FMath::RoundToInt(Uv.X * 4096.f)) + 65536) << 32)
       | uint64(uint32(FMath::RoundToInt(Uv.Y * 4096.f)) + 131072);
 }

 static bool Extract(UStaticMesh* Mesh, FSnapshot& Out) {
  if (!Mesh) return false;
  const FStaticMeshRenderData* RenderData = Mesh->GetRenderData();
  if (!RenderData || RenderData->LODResources.IsEmpty()) return false;
  const FStaticMeshLODResources& Lod = RenderData->LODResources[0];
  const FPositionVertexBuffer& Positions = Lod.VertexBuffers.PositionVertexBuffer;
  const FStaticMeshVertexBuffer& Vertices = Lod.VertexBuffers.StaticMeshVertexBuffer;
  const uint32 Count = Positions.GetNumVertices();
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
   if (Position.ContainsNaN()) return false;
   Out.Positions[I] = Position;
   const FVector4f Normal = Vertices.VertexTangentZ(I);
   Out.Normals[I] = FVector(Normal.X, Normal.Y, Normal.Z).GetSafeNormal();
   const FVector4f Tangent = Vertices.VertexTangentX(I);
   Out.Tangents[I] = FProcMeshTangent(FVector(Tangent.X, Tangent.Y, Tangent.Z), Normal.W < 0.f);
   const FVector2f Uv = Vertices.GetVertexUV(I, 0);
   Out.UV0[I] = FVector2D(Uv.X, Uv.Y);
  }
  for (const FStaticMeshSection& Source : Lod.Sections) {
   if (Source.NumTriangles == 0) continue;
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
   if (Section.Triangles.IsEmpty()) Out.Sections.Pop();
  }
  Out.bValid = !Out.Sections.IsEmpty();
  return Out.bValid;
 }

 static bool CheckMoveBounds(const FSnapshot& Base, const FSnapshot& Target, const FPair& Pair) {
  double TotalMove = 0.0;
  float MaxMove = 0.f;
  int32 Mapped = 0;
  const int32 Num = Base.Positions.Num();
  for (int32 I = 0; I < Num; ++I) {
   const int32 Match = Pair.bIdentity ? I : (Pair.ToVertex.IsValidIndex(I) ? Pair.ToVertex[I] : INDEX_NONE);
   if (Match == INDEX_NONE || !Target.Positions.IsValidIndex(Match)) continue;
   const float Move = FVector::Dist(Base.Positions[I], Target.Positions[Match]);
   TotalMove += Move;
   MaxMove = FMath::Max(MaxMove, Move);
   ++Mapped;
  }
  if (Mapped == 0) return false;
  const float MeanMove = float(TotalMove / double(Mapped));
  return MeanMove <= MaxMeanMoveCm && MaxMove <= MaxVertexMoveCm;
 }

 static bool IsIdenticalTopology(const FSnapshot& Base, const FSnapshot& Target) {
  if (!Base.bValid || !Target.bValid
      || Base.Positions.Num() != Target.Positions.Num()
      || Base.Sections.Num() != Target.Sections.Num())
   return false;
  for (int32 S = 0; S < Base.Sections.Num(); ++S) {
   const FSection& A = Base.Sections[S];
   const FSection& B = Target.Sections[S];
   if (A.MaterialIndex != B.MaterialIndex
       || A.Vertices.Num() != B.Vertices.Num()
       || A.Triangles.Num() != B.Triangles.Num())
    return false;
   if (FMemory::Memcmp(A.Vertices.GetData(), B.Vertices.GetData(), A.Vertices.Num() * sizeof(int32)) != 0)
    return false;
   if (FMemory::Memcmp(A.Triangles.GetData(), B.Triangles.GetData(), A.Triangles.Num() * sizeof(int32)) != 0)
    return false;
  }
  for (int32 I = 0; I < Base.UV0.Num(); ++I) {
   if (UvKey(Base.UV0[I]) != UvKey(Target.UV0[I])) return false;
  }
  return true;
 }

 static bool BuildPair(const FSnapshot& Base, const FSnapshot& Target, FPair& Out) {
  Out = FPair();
  Out.bResolved = true;
  if (!Base.bValid || !Target.bValid
      || Base.Positions.Num() != Target.Positions.Num()
      || Base.Sections.Num() != Target.Sections.Num())
   return false;

  // Fast path: identical vertex/index/UV layout across frames of one GLB clip.
  if (IsIdenticalTopology(Base, Target)) {
   Out.bIdentity = true;
   Out.bCompatible = CheckMoveBounds(Base, Target, Out);
   return Out.bCompatible;
  }

  // Fallback path: reorder-safe 1:1 per-section triangle UV0 matching.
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

   auto GlobalTri = [](const FSection& Section, int32 Tri) {
    TArray<int32> Corners;
    Corners.Reserve(3);
    for (int32 C = 0; C < 3; ++C) {
     const int32 Local = Section.Triangles[Tri * 3 + C];
     Corners.Add(Section.Vertices.IsValidIndex(Local) ? Section.Vertices[Local] : INDEX_NONE);
    }
    return Corners;
   };
   auto Signature = [](const FSnapshot& Snap, const TArray<int32>& Corners) {
    TArray<uint64> Keys;
    Keys.Reserve(3);
    for (const int32 Corner : Corners) Keys.Add(UvKey(Snap.UV0[Corner]));
    Keys.Sort();
    return Keys;
   };

   TMap<TArray<uint64>, TArray<int32>> TargetTris;
   const int32 TriCount = TargetSection.Triangles.Num() / 3;
   for (int32 T = 0; T < TriCount; ++T)
    TargetTris.FindOrAdd(Signature(Target, GlobalTri(TargetSection, T))).Add(T);
   TArray<bool> UsedTri;
   UsedTri.Init(false, TriCount);

   for (int32 T = 0; T < TriCount; ++T) {
    const TArray<int32> BaseCorners = GlobalTri(BaseSection, T);
    if (BaseCorners.Contains(INDEX_NONE)) return false;
    const TArray<int32>* Candidates = TargetTris.Find(Signature(Base, BaseCorners));
    if (!Candidates) return false;
    int32 BestTri = INDEX_NONE;
    float BestScore = TNumericLimits<float>::Max();
    TArray<int32> BestCorners;
    for (const int32 Candidate : *Candidates) {
     if (UsedTri[Candidate]) continue;
     const TArray<int32> TargetCorners = GlobalTri(TargetSection, Candidate);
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
    const TArray<int32> TargetCorners = GlobalTri(TargetSection, BestTri);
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
  Out.bCompatible = CheckMoveBounds(Base, Target, Out);
  return Out.bCompatible;
 }

public:
 const FSnapshot* Snapshot(UStaticMesh* Mesh) {
  if (!Mesh) return nullptr;
  const TWeakObjectPtr<UStaticMesh> Key(Mesh);
  if (const FSnapshot* Found = Snapshots.Find(Key)) return Found->bValid ? Found : nullptr;
  FSnapshot Fresh;
  const bool bOk = Extract(Mesh, Fresh);
  FSnapshot& Stored = Snapshots.Add(Key, MoveTemp(Fresh));
  return bOk ? &Stored : nullptr;
 }

 const FPair* GetPair(UStaticMesh* MeshA, UStaticMesh* MeshB, const FSnapshot& SnapA, const FSnapshot& SnapB) {
  if (!MeshA || !MeshB) return nullptr;
  FNpcMeshPairKey Key{MeshA, MeshB};
  FPair& Pair = Pairs.FindOrAdd(Key);
  if (!Pair.bResolved) BuildPair(SnapA, SnapB, Pair);
  return &Pair;
 }

 void Reset() {
  Snapshots.Reset();
  Pairs.Reset();
 }
};

// Per-NPC procedural morph component that interpolates between two compatible
// static-mesh clip frames at display frame rate, falling back cleanly to the
// original StaticMeshComponent whenever a morph is unnecessary or unsafe.
class FNpcMorphSlot {
 TWeakObjectPtr<AStaticMeshActor> Actor;
 TWeakObjectPtr<UProceduralMeshComponent> Procedural;
 TWeakObjectPtr<UStaticMesh> BuiltBaseMesh;
 int32 BuiltSectionCount = 0;
 bool bSectionsBuilt = false;
 TArray<FVector> ScratchPositions;
 TArray<FVector> ScratchNormals;
 TArray<FVector2D> ScratchUV;
 TArray<FProcMeshTangent> ScratchTangents;

 UProceduralMeshComponent* EnsureProcedural(AStaticMeshActor* InActor) {
  if (auto* Existing = Procedural.Get()) {
   if (Existing->GetOwner() == InActor) return Existing;
   Existing->DestroyComponent();
   Procedural.Reset();
   BuiltBaseMesh.Reset();
   BuiltSectionCount = 0;
   bSectionsBuilt = false;
  }
  auto* MeshComp = NewObject<UProceduralMeshComponent>(InActor);
  if (!MeshComp) return nullptr;
  MeshComp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  MeshComp->SetCastShadow(InActor->GetStaticMeshComponent() ? bool(InActor->GetStaticMeshComponent()->CastShadow) : true);
  MeshComp->SetVisibility(false);
  MeshComp->RegisterComponent();
  MeshComp->AttachToComponent(InActor->GetRootComponent(),
                              FAttachmentTransformRules::SnapToTargetIncludingScale);
  MeshComp->SetRelativeTransform(FTransform::Identity);
  Procedural = MeshComp;
  return MeshComp;
 }

public:
 void ShowStatic(AStaticMeshActor* InActor, UStaticMesh* Mesh = nullptr) {
  if (auto* MeshComp = Procedural.Get()) {
   if (MeshComp->IsVisible()) MeshComp->SetVisibility(false);
  }
  if (!InActor) return;
  if (auto* Static = InActor->GetStaticMeshComponent()) {
   if (Mesh && Static->GetStaticMesh() != Mesh) Static->SetStaticMesh(Mesh);
   if (!Static->IsVisible()) Static->SetVisibility(true);
  }
 }

 bool Apply(AStaticMeshActor* InActor, UStaticMesh* MeshA, UStaticMesh* MeshB, float Alpha, FNpcMorphCache& Cache) {
  if (!InActor || !InActor->GetStaticMeshComponent() || !MeshA) {
   ShowStatic(InActor, MeshA);
   return false;
  }
  if (Actor.Get() != InActor) {
   if (auto* OldActor = Actor.Get()) ShowStatic(OldActor);
   Actor = InActor;
   BuiltBaseMesh.Reset();
   BuiltSectionCount = 0;
   bSectionsBuilt = false;
  }
  if (InActor->IsHidden()) {
   ShowStatic(InActor, MeshA);
   return false;
  }
  if (!MeshB || MeshA == MeshB || Alpha <= 0.01f) {
   ShowStatic(InActor, MeshA);
   return false;
  }
  if (Alpha >= 0.99f) {
   ShowStatic(InActor, MeshB);
   return false;
  }

  // Snapshot may grow the map and move its entries: take both pointers
  // only once both meshes are in it.
  Cache.Snapshot(MeshA);Cache.Snapshot(MeshB);
  const FNpcMorphCache::FSnapshot* SnapA = Cache.Snapshot(MeshA);
  const FNpcMorphCache::FSnapshot* SnapB = Cache.Snapshot(MeshB);
  if (!SnapA || !SnapB) {
   ShowStatic(InActor, MeshA);
   return false;
  }
  const FNpcMorphCache::FPair* Pair = Cache.GetPair(MeshA, MeshB, *SnapA, *SnapB);
  if (!Pair || !Pair->bCompatible) {
   ShowStatic(InActor, MeshA);
   return false;
  }

  auto* MeshComp = EnsureProcedural(InActor);
  if (!MeshComp) {
   ShowStatic(InActor, MeshA);
   return false;
  }
  auto* Static = InActor->GetStaticMeshComponent();
  if (Static->GetStaticMesh() != MeshA) Static->SetStaticMesh(MeshA);

  const bool bRebuild = !bSectionsBuilt || BuiltBaseMesh.Get() != MeshA
                     || BuiltSectionCount != SnapA->Sections.Num();
  if (bRebuild && bSectionsBuilt && BuiltSectionCount != SnapA->Sections.Num()) {
   MeshComp->ClearAllMeshSections();
  }

  static const TArray<FColor> NoColors;
  for (int32 S = 0; S < SnapA->Sections.Num(); ++S) {
   const FNpcMorphCache::FSection& Section = SnapA->Sections[S];
   const int32 VCount = Section.Vertices.Num();
   ScratchPositions.SetNum(VCount);
   ScratchNormals.SetNum(VCount);
   ScratchUV.SetNum(VCount);
   ScratchTangents.SetNum(VCount);
   for (int32 I = 0; I < VCount; ++I) {
    const int32 Global = Section.Vertices[I];
    const int32 Match = Pair->bIdentity
        ? Global
        : (Pair->ToVertex.IsValidIndex(Global) ? Pair->ToVertex[Global] : Global);
    ScratchPositions[I] = FMath::Lerp(SnapA->Positions[Global], SnapB->Positions[Match], Alpha);
    ScratchNormals[I] = FMath::Lerp(SnapA->Normals[Global], SnapB->Normals[Match], Alpha).GetSafeNormal();
    ScratchTangents[I] = FProcMeshTangent(
        FMath::Lerp(SnapA->Tangents[Global].TangentX, SnapB->Tangents[Match].TangentX, Alpha).GetSafeNormal(),
        SnapA->Tangents[Global].bFlipTangentY);
    ScratchUV[I] = SnapA->UV0[Global];
   }
   if (bRebuild) {
    MeshComp->CreateMeshSection(S, ScratchPositions, Section.Triangles, ScratchNormals, ScratchUV,
                                NoColors, ScratchTangents, false);
    UMaterialInterface* Mat = MeshA->GetMaterial(Section.MaterialIndex);
    if (!Mat && Static) Mat = Static->GetMaterial(Section.MaterialIndex);
    if (Mat) MeshComp->SetMaterial(S, Mat);
   } else {
    MeshComp->UpdateMeshSection(S, ScratchPositions, ScratchNormals, ScratchUV, NoColors, ScratchTangents);
   }
  }
  BuiltBaseMesh = MeshA;
  BuiltSectionCount = SnapA->Sections.Num();
  bSectionsBuilt = true;
  if (!MeshComp->IsVisible()) MeshComp->SetVisibility(true);
  if (Static->IsVisible()) Static->SetVisibility(false);
  return true;
 }

 void Reset() {
  if (auto* A = Actor.Get()) ShowStatic(A);
  if (auto* MeshComp = Procedural.Get()) MeshComp->DestroyComponent();
  Procedural.Reset();
  Actor.Reset();
  BuiltBaseMesh.Reset();
  BuiltSectionCount = 0;
  bSectionsBuilt = false;
 }
};

} // namespace Ashen
