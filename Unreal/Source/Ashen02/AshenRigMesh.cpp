#include "AshenRigMesh.h"
#include "DynamicMeshBuilder.h"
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

struct FAshenRigProxySection {
 UMaterialInterface* Material = nullptr;
 FStaticMeshVertexBuffers VertexBuffers;
 FDynamicMeshIndexBuffer32 IndexBuffer;
 FLocalVertexFactory VertexFactory;
 bool bVisible = true;

 explicit FAshenRigProxySection(ERHIFeatureLevel::Type FeatureLevel)
  : VertexFactory(FeatureLevel, "FAshenRigProxySection") {}
};

struct FAshenSectionPayload {
 int32 SectionIndex = 0;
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
  , MaterialRelevance(Component->GetMaterialRelevance(GetScene().GetShaderPlatform())) {
  const int32 NumSections = Component->Sections.Num();
  Sections.AddZeroed(NumSections);
  for (int32 S = 0; S < NumSections; ++S) {
   const FAshenRigSection& Src = Component->Sections[S];
   const int32 NumVerts = Src.Positions.Num();
   if (NumVerts <= 0 || Src.Indices.Num() <= 0) continue;

   FAshenRigProxySection* Sec = new FAshenRigProxySection(GetScene().GetFeatureLevel());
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
   Sec->VertexBuffers.InitFromDynamicVertex(&Sec->VertexFactory, Verts, 1);

   BeginInitResource(&Sec->VertexBuffers.PositionVertexBuffer);
   BeginInitResource(&Sec->VertexBuffers.StaticMeshVertexBuffer);
   BeginInitResource(&Sec->VertexBuffers.ColorVertexBuffer);
   BeginInitResource(&Sec->IndexBuffer);
   BeginInitResource(&Sec->VertexFactory);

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
   Sec->VertexFactory.ReleaseResource();
   delete Sec;
  }
 }

 void UpdateSections_RenderThread(FRHICommandListBase& RHICmdList, TArray<FAshenSectionPayload>&& Updates) {
  for (const FAshenSectionPayload& U : Updates) {
   if (!Sections.IsValidIndex(U.SectionIndex) || !Sections[U.SectionIndex]) continue;
   FAshenRigProxySection* Sec = Sections[U.SectionIndex];
   const int32 NumVerts = U.Positions.Num();
   if (NumVerts <= 0 || NumVerts != int32(Sec->VertexBuffers.PositionVertexBuffer.GetNumVertices())) continue;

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
  }
 }

 void SetSectionVisibility_RenderThread(int32 SectionIndex, bool bNewVisible) {
  if (Sections.IsValidIndex(SectionIndex) && Sections[SectionIndex]) {
   Sections[SectionIndex]->bVisible = bNewVisible;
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
    BatchElement.IndexBuffer = &Sec->IndexBuffer;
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

void UAshenRigMeshComponent::CommitUpdates(const TArray<int32, TInlineAllocator<16>>& DirtySections) {
 if (DirtySections.IsEmpty()) return;
 if (SceneProxy && !IsRenderStateDirty()) {
  TArray<FAshenSectionPayload> Payload;
  Payload.Reserve(DirtySections.Num());
  for (int32 S : DirtySections) {
   if (!Sections.IsValidIndex(S) || Sections[S].Positions.IsEmpty()) continue;
   FAshenSectionPayload& P = Payload.AddDefaulted_GetRef();
   P.SectionIndex = S;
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
