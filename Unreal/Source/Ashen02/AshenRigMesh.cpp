#include "AshenRigMesh.h"
#include "DynamicMeshBuilder.h"
#include "GPUSkinVertexFactory.h"
#include "HAL/PlatformMisc.h"
#include "LocalVertexFactory.h"
#include "MaterialDomain.h"
#include "Materials/Material.h"
#include "Materials/MaterialRenderProxy.h"
#include "PrimitiveSceneProxy.h"
#include "PrimitiveUniformShaderParametersBuilder.h"
#include "RenderingThread.h"
#include "SceneManagement.h"
#include "StaticMeshResources.h"

namespace {

// RB_RIG_VELOCITY=0: no per-vertex motion vectors (the look before 31.12.2026).
bool RigVelocityOn() {
 static const bool On = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RIG_VELOCITY")) != TEXT("0");
 return On;
}

// FLocalVertexFactory takes the current vertex as the previous one, so a mesh
// skinned on the CPU has no motion of its own and temporal AA smears it. The
// engine's pass-through mode of the same shaders (no new permutations) reads
// the previous positions from a buffer. FGPUSkinPassthroughVertexFactory is not
// exported from Engine, and FLocalVertexFactoryShaderParameters casts to it, so
// this class repeats its members in the same order (UE 5.9). Engine code only
// reads LooseParametersUniformBuffer and VertexAttributesToBind (None: the
// ordinary streams stay bound).
class FAshenRigVertexFactory final : public FLocalVertexFactory {
 using FEngine = FGPUSkinPassthroughVertexFactory;
public:
 FAshenRigVertexFactory(ERHIFeatureLevel::Type FeatureLevel, bool bMotion)
  : FLocalVertexFactory(FeatureLevel, "FAshenRigVertexFactory") {
  bGPUSkinPassThrough = bMotion;
 }

 virtual void InitRHI(FRHICommandListBase& RHICmdList) override {
  if (bGPUSkinPassThrough) {
   Data.PreSkinPositionComponentSRV = Data.PositionComponentSRV;
   const FGPUSkinPassThroughFactoryLooseParameters P = Loose(~0u, nullptr);
   LooseParametersUniformBuffer = TUniformBufferRef<FGPUSkinPassThroughFactoryLooseParameters>::CreateUniformBufferImmediate(P, UniformBuffer_MultiFrame);
  }
  FLocalVertexFactory::InitRHI(RHICmdList);
 }
 virtual void ReleaseRHI() override {
  LooseParametersUniformBuffer.SafeRelease();
  FLocalVertexFactory::ReleaseRHI();
 }
 // The shader uses Previous only in the frame with this number.
 void SetPrevious(FRHICommandListBase& RHICmdList, uint32 Frame, FRHIShaderResourceView* Previous) {
  LooseParametersUniformBuffer.UpdateUniformBufferImmediate(RHICmdList, Loose(Frame, Previous));
 }

private:
 FGPUSkinPassThroughFactoryLooseParameters Loose(uint32 Frame, FRHIShaderResourceView* Previous) const {
  FGPUSkinPassThroughFactoryLooseParameters P;
  P.FrameNumber = Frame;
  P.PositionBuffer = Data.PositionComponentSRV;
  P.PreviousPositionBuffer = Previous ? Previous : Data.PositionComponentSRV;
  P.PreSkinnedTangentBuffer = Data.TangentsSRV;
  return P;
 }

 // Mirror of FGPUSkinPassthroughVertexFactory, see above.
 TUniformBufferRef<FGPUSkinPassThroughFactoryLooseParameters> LooseParametersUniformBuffer;
 TStaticArray<FRHIBuffer*, FEngine::NumAttributes> SourceStreamBuffers{ InPlace, nullptr };
 TStaticArray<TRefCountPtr<FRHIStreamSourceSlot>, FEngine::NumAttributes> StreamSourceSlots;
 TStaticArray<FRHIShaderResourceView*, FEngine::NumShaderResources> SRVs{ InPlace, nullptr };
 FRHIShaderResourceView* PreSkinnedTangentSRV = nullptr;
 uint32 UpdatedFrameNumber = ~0u;
 uint32 NumVertices = 0;
 FEngine::EVertexAttributeFlags VertexAttributesRequested = FEngine::EVertexAttributeFlags::None;
 FEngine::EVertexAttributeFlags VertexAttributesToBind = FEngine::EVertexAttributeFlags::None;
 EPixelFormat TangentFormat = PF_Unknown;
};
static_assert(sizeof(FAshenRigVertexFactory) == sizeof(FGPUSkinPassthroughVertexFactory),
 "FGPUSkinPassthroughVertexFactory changed in the engine: update the mirrored members");

struct FAshenRigProxySection {
 UMaterialInterface* Material = nullptr;
 FStaticMeshVertexBuffers VertexBuffers;
 FDynamicMeshIndexBuffer32 IndexBuffer;
 FDynamicMeshIndexBuffer32 NearCut; // in use while it has elements
 FAshenRigVertexFactory VertexFactory;
 bool bVisible = true;
 // Motion vectors: the pose on screen and the one before it.
 FPositionVertexBuffer Previous;
 TArray<FVector3f> Shown;

 FAshenRigProxySection(ERHIFeatureLevel::Type FeatureLevel, bool bMotion)
  : VertexFactory(FeatureLevel, bMotion) {}
};

struct FAshenSectionPayload {
 int32 SectionIndex = 0;
 uint32 Frame = 0;
 TArray<FVector3f> Positions;
 TArray<FAshenPackedTangent> Tangents;
};

class FAshenRigSceneProxy final : public FPrimitiveSceneProxy {
public:
 SIZE_T GetTypeHash() const override {
  static size_t UniquePointer;
  return reinterpret_cast<size_t>(&UniquePointer);
 }

 explicit FAshenRigSceneProxy(UAshenRigMeshComponent* Component)
  : FPrimitiveSceneProxy(Component)
  , MaterialRelevance(Component->GetMaterialRelevance(GetScene().GetShaderPlatform()))
  , bMotion(RigVelocityOn() && IsGPUSkinPassThroughSupported(GetScene().GetShaderPlatform())) {
  const int32 NumSections = Component->Sections.Num();
  Sections.AddZeroed(NumSections);
  for (int32 S = 0; S < NumSections; ++S) {
   const FAshenRigSection& Src = Component->Sections[S];
   const int32 NumVerts = Src.Positions.Num();
   if (NumVerts <= 0 || Src.Indices.Num() <= 0) continue;

   FAshenRigProxySection* Sec = new FAshenRigProxySection(GetScene().GetFeatureLevel(), bMotion);
   TArray<FDynamicMeshVertex> Verts;
   Verts.SetNumUninitialized(NumVerts);
   for (int32 I = 0; I < NumVerts; ++I) {
    FDynamicMeshVertex& V = Verts[I];
    V.Position = Src.Positions[I];
    V.Color = FColor::White;
    V.TextureCoordinate[0] = I < Src.Uvs.Num() ? Src.Uvs[I] : FVector2f::ZeroVector;
    V.TangentX = Src.Tangents[I].TangentX;
    V.TangentZ = Src.Tangents[I].TangentZ;
   }

   Sec->IndexBuffer.Indices = Src.Indices;
   Sec->VertexBuffers.StaticMeshVertexBuffer.SetUseHighPrecisionTangentBasis(false);
   // InitFromDynamicVertex queues all three vertex buffers and the factory.
   Sec->VertexBuffers.InitFromDynamicVertex(&Sec->VertexFactory, Verts, 1);

   BeginInitResource(&Sec->IndexBuffer);
   if (Src.NearCut.Num() == Src.Indices.Num()) {
    Sec->NearCut.Indices = Src.NearCut;
    BeginInitResource(&Sec->NearCut);
   }
   if (bMotion) Sec->Shown = Src.Positions;

   Sec->Material = Component->GetMaterial(S);
   if (!Sec->Material) Sec->Material = UMaterial::GetDefaultMaterial(MD_Surface);
   Sec->bVisible = Src.bVisible;
   Sections[S] = Sec;
  }
 }

 virtual ~FAshenRigSceneProxy() override {
  for (FAshenRigProxySection* Sec : Sections) {
   if (!Sec) continue;
   Sec->VertexBuffers.PositionVertexBuffer.ReleaseResource();
   Sec->VertexBuffers.StaticMeshVertexBuffer.ReleaseResource();
   Sec->VertexBuffers.ColorVertexBuffer.ReleaseResource();
   Sec->IndexBuffer.ReleaseResource();
   Sec->NearCut.ReleaseResource();
   Sec->VertexFactory.ReleaseResource();
   Sec->Previous.ReleaseResource();
   delete Sec;
  }
 }

 void UpdateSections_RenderThread(FRHICommandListBase& RHICmdList, TArray<FAshenSectionPayload>&& Updates) {
  for (FAshenSectionPayload& U : Updates) {
   if (!Sections.IsValidIndex(U.SectionIndex) || !Sections[U.SectionIndex]) continue;
   FAshenRigProxySection* Sec = Sections[U.SectionIndex];
   const int32 NumVerts = U.Positions.Num();
   if (NumVerts <= 0 || NumVerts != int32(Sec->VertexBuffers.PositionVertexBuffer.GetNumVertices())) continue;

   if (bMotion) UpdateMotion(RHICmdList, *Sec, U);
   {
    auto& PosVB = Sec->VertexBuffers.PositionVertexBuffer;
    const uint32 Bytes = uint32(NumVerts) * sizeof(FVector3f);
    if (PosVB.VertexBufferRHI.IsValid() && Bytes == PosVB.GetNumVertices() * PosVB.GetStride()) {
     void* Dst = RHICmdList.LockBuffer(PosVB.VertexBufferRHI, 0, Bytes, RLM_WriteOnly);
     FMemory::Memcpy(Dst, U.Positions.GetData(), Bytes);
     RHICmdList.UnlockBuffer(PosVB.VertexBufferRHI);
    }
   }
   {
    auto& TanVB = Sec->VertexBuffers.StaticMeshVertexBuffer;
    const uint32 Bytes = uint32(NumVerts) * sizeof(FAshenPackedTangent);
    if (TanVB.TangentsVertexBuffer.VertexBufferRHI.IsValid() && Bytes == TanVB.GetTangentSize()) {
     void* Dst = RHICmdList.LockBuffer(TanVB.TangentsVertexBuffer.VertexBufferRHI, 0, Bytes, RLM_WriteOnly);
     FMemory::Memcpy(Dst, U.Tangents.GetData(), Bytes);
     RHICmdList.UnlockBuffer(TanVB.TangentsVertexBuffer.VertexBufferRHI);
    }
   }
   if (bMotion) Sec->Shown = MoveTemp(U.Positions);
  }
 }

 // Hands the pose of the last picture to the shader. A mesh that never changes
 // its vertices (weapon, helmet, shield) does not come here: its motion is the
 // component transform.
 void UpdateMotion(FRHICommandListBase& RHICmdList, FAshenRigProxySection& Sec, const FAshenSectionPayload& U) {
  const int32 Num = U.Positions.Num();
  bAlwaysHasVelocity = true;
  bool bValid = Sec.Shown.Num() == Num;
  if (bValid) {
   // Teleport or level change: a jump of the whole part is not motion.
   FVector3f Step = FVector3f::ZeroVector;
   const int32 Stride = FMath::Max(1, Num / 16);
   int32 Count = 0;
   for (int32 I = 0; I < Num; I += Stride, ++Count) Step += U.Positions[I] - Sec.Shown[I];
   bValid = (Step / float(Count)).SizeSquared() < 100.f * 100.f;
  }
  if (bValid) {
   if (!Sec.Previous.IsInitialized()) {
    Sec.Previous.Init(Sec.Shown);
    Sec.Previous.InitResource(RHICmdList);
   } else {
    const uint32 Bytes = uint32(Num) * sizeof(FVector3f);
    void* Dst = RHICmdList.LockBuffer(Sec.Previous.VertexBufferRHI, 0, Bytes, RLM_WriteOnly);
    FMemory::Memcpy(Dst, Sec.Shown.GetData(), Bytes);
    RHICmdList.UnlockBuffer(Sec.Previous.VertexBufferRHI);
   }
  }
  Sec.VertexFactory.SetPrevious(RHICmdList, bValid ? U.Frame : ~0u, bValid ? Sec.Previous.GetSRV() : nullptr);
 }

 void SetNearCut_RenderThread(FRHICommandListBase& RHICmdList, int32 SectionIndex, TArray<uint32>&& Left) {
  if (!Sections.IsValidIndex(SectionIndex) || !Sections[SectionIndex]) return;
  FAshenRigProxySection& Sec = *Sections[SectionIndex];
  if (!Left.IsEmpty() && Left.Num() != Sec.IndexBuffer.Indices.Num()) return;
  Sec.NearCut.ReleaseResource();
  Sec.NearCut.Indices = MoveTemp(Left);
  if (!Sec.NearCut.Indices.IsEmpty()) Sec.NearCut.InitResource(RHICmdList);
 }

 void SetSectionVisibility_RenderThread(int32 SectionIndex, bool bNewVisible) {
  if (Sections.IsValidIndex(SectionIndex) && Sections[SectionIndex]) {
   Sections[SectionIndex]->bVisible = bNewVisible;
   Sections[SectionIndex]->Shown.Reset(); // hidden parts are not updated: no motion on return
  }
 }

 virtual void GetDynamicMeshElements(const TArray<const FSceneView*>& Views, const FSceneViewFamily& ViewFamily,
                                     uint32 VisibilityMap, FMeshElementCollector& Collector) const override {
  FDynamicPrimitiveUniformBuffer* DynamicPUB = nullptr;
  for (const FAshenRigProxySection* Sec : Sections) {
   if (!Sec || !Sec->bVisible) continue;
   FMaterialRenderProxy* MaterialProxy = Sec->Material->GetRenderProxy();
   for (int32 ViewIndex = 0; ViewIndex < Views.Num(); ++ViewIndex) {
    if (!(VisibilityMap & (1u << ViewIndex))) continue;
    FMeshBatch& Mesh = Collector.AllocateMesh();
    FMeshBatchElement& BatchElement = Mesh.Elements[0];
    BatchElement.IndexBuffer = Sec->NearCut.Indices.IsEmpty() ? &Sec->IndexBuffer : &Sec->NearCut;
    Mesh.bWireframe = false;
    Mesh.VertexFactory = &Sec->VertexFactory;
    Mesh.MaterialRenderProxy = MaterialProxy;

    if (!DynamicPUB) {
     DynamicPUB = &Collector.AllocateOneFrameResource<FDynamicPrimitiveUniformBuffer>();
     FPrimitiveUniformShaderParametersBuilder Builder;
     BuildUniformShaderParameters(Builder);
     DynamicPUB->Set(Collector.GetRHICommandList(), Builder);
    }
    BatchElement.PrimitiveUniformBufferResource = &DynamicPUB->UniformBuffer;

    BatchElement.FirstIndex = 0;
    BatchElement.NumPrimitives = Sec->IndexBuffer.Indices.Num() / 3;
    BatchElement.MinVertexIndex = 0;
    BatchElement.MaxVertexIndex = Sec->VertexBuffers.PositionVertexBuffer.GetNumVertices() - 1;
    Mesh.ReverseCulling = IsLocalToWorldDeterminantNegative();
    Mesh.Type = PT_TriangleList;
    Mesh.DepthPriorityGroup = SDPG_World;
    Mesh.bCanApplyViewModeOverrides = false;
    Collector.AddMesh(ViewIndex, Mesh);
   }
  }
 }

 virtual FPrimitiveViewRelevance GetViewRelevance(const FSceneView* View) const override {
  FPrimitiveViewRelevance Result;
  Result.bDrawRelevance = IsShown(View);
  Result.bShadowRelevance = IsShadowCast(View);
  Result.bDynamicRelevance = true;
  Result.bRenderInMainPass = ShouldRenderInMainPass();
  Result.bUsesLightingChannels = GetLightingChannelMask() != GetDefaultLightingChannelMask();
  Result.bRenderCustomDepth = ShouldRenderCustomDepth();
  Result.bTranslucentSelfShadow = bCastVolumetricTranslucentShadow;
  MaterialRelevance.SetPrimitiveViewRelevance(Result);
  Result.bVelocityRelevance = DrawsVelocity() && Result.bOpaque && Result.bRenderInMainPass;
  return Result;
 }

 virtual bool CanBeOccluded() const override { return !MaterialRelevance.bDisableDepthTest; }
 virtual uint32 GetMemoryFootprint() const override { return sizeof(*this) + GetAllocatedSize(); }

private:
 TArray<FAshenRigProxySection*> Sections;
 FMaterialRelevance MaterialRelevance;
 const bool bMotion;
};

} // namespace

UAshenRigMeshComponent::UAshenRigMeshComponent(const FObjectInitializer& ObjectInitializer)
 : Super(ObjectInitializer) {
 bUseAsOccluder = false;
}

void UAshenRigMeshComponent::ClearAllSections() {
 Sections.Reset();
 UpdateLocalBounds();
 MarkRenderStateDirty();
}

FAshenRigSection& UAshenRigMeshComponent::EnsureSection(int32 SectionIndex) {
 if (SectionIndex >= Sections.Num()) {
  Sections.SetNum(SectionIndex + 1, EAllowShrinking::No);
 }
 return Sections[SectionIndex];
}

void UAshenRigMeshComponent::FinalizeCreatedSection(int32 SectionIndex) {
 if (!Sections.IsValidIndex(SectionIndex)) return;
 FAshenRigSection& Sec = Sections[SectionIndex];
 FBox Box(ForceInit);
 for (const FVector3f& P : Sec.Positions) Box += FVector(P);
 Sec.LocalBox = Box;
 Sec.bVisible = true;
 UpdateLocalBounds();
 MarkRenderStateDirty();
}

void UAshenRigMeshComponent::SetSectionVisible(int32 SectionIndex, bool bNewVisible) {
 if (!Sections.IsValidIndex(SectionIndex) || Sections[SectionIndex].bVisible == bNewVisible) return;
 Sections[SectionIndex].bVisible = bNewVisible;
 if (SceneProxy && !IsRenderStateDirty()) {
  FAshenRigSceneProxy* Proxy = static_cast<FAshenRigSceneProxy*>(SceneProxy);
  ENQUEUE_RENDER_COMMAND(FAshenRigMeshVisibility)([Proxy, SectionIndex, bNewVisible](FRHICommandListImmediate&) {
   Proxy->SetSectionVisibility_RenderThread(SectionIndex, bNewVisible);
  });
 }
}

void UAshenRigMeshComponent::SetNearCut(int32 SectionIndex, const TArray<uint32>& Left) {
 if (!Sections.IsValidIndex(SectionIndex) || Sections[SectionIndex].NearCut == Left) return;
 Sections[SectionIndex].NearCut = Left;
 if (SceneProxy && !IsRenderStateDirty()) {
  FAshenRigSceneProxy* Proxy = static_cast<FAshenRigSceneProxy*>(SceneProxy);
  ENQUEUE_RENDER_COMMAND(FAshenRigMeshNearCut)([Proxy, SectionIndex, Copy = Left](FRHICommandListImmediate& RHICmdList) mutable {
   Proxy->SetNearCut_RenderThread(RHICmdList, SectionIndex, MoveTemp(Copy));
  });
 }
}

void UAshenRigMeshComponent::CommitUpdates(const TArray<int32, TInlineAllocator<16>>& DirtySections) {
 if (DirtySections.IsEmpty()) return;
 if (SceneProxy && !IsRenderStateDirty()) {
  TArray<FAshenSectionPayload> Payload;
  Payload.Reserve(DirtySections.Num());
  for (int32 S : DirtySections) {
   if (!Sections.IsValidIndex(S) || Sections[S].Positions.IsEmpty()) continue;
   FAshenSectionPayload& P = Payload.AddDefaulted_GetRef();
   P.SectionIndex = S;
   P.Frame = uint32(GFrameCounter);
   P.Positions = Sections[S].Positions;
   P.Tangents = Sections[S].Tangents;
  }
  if (!Payload.IsEmpty()) {
   FAshenRigSceneProxy* Proxy = static_cast<FAshenRigSceneProxy*>(SceneProxy);
   ENQUEUE_RENDER_COMMAND(FAshenRigMeshBatchUpdate)([Proxy, Updates = MoveTemp(Payload)](FRHICommandListImmediate& RHICmdList) mutable {
    Proxy->UpdateSections_RenderThread(RHICmdList, MoveTemp(Updates));
   });
  }
 }
 UpdateLocalBounds();
 MarkRenderTransformDirty();
}

void UAshenRigMeshComponent::UpdateLocalBounds() {
 FBox Box(ForceInit);
 for (const FAshenRigSection& Sec : Sections) {
  if (Sec.LocalBox.IsValid) Box += Sec.LocalBox;
 }
 LocalBounds = Box.IsValid ? FBoxSphereBounds(Box) : FBoxSphereBounds(FVector::ZeroVector, FVector::ZeroVector, 0.f);
 UpdateBounds();
}

FPrimitiveSceneProxy* UAshenRigMeshComponent::CreateSceneProxy() {
 return Sections.Num() > 0 ? new FAshenRigSceneProxy(this) : nullptr;
}

FBoxSphereBounds UAshenRigMeshComponent::CalcBounds(const FTransform& LocalToWorld) const {
 FBoxSphereBounds Ret(LocalBounds.TransformBy(LocalToWorld));
 Ret.BoxExtent *= BoundsScale;
 Ret.SphereRadius *= BoundsScale;
 return Ret;
}
