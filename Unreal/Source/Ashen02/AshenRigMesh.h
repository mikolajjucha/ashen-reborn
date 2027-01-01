#pragma once

#include "CoreMinimal.h"
#include "Components/MeshComponent.h"
#include "PackedNormal.h"
#include "AshenRigMesh.generated.h"

struct FAshenPackedTangent {
 FPackedNormal TangentX;
 FPackedNormal TangentZ;
};
static_assert(sizeof(FAshenPackedTangent) == 8, "Packed tangent pair must be 8 bytes");

struct FAshenRigSection {
 TArray<FVector3f> Positions;
 TArray<FAshenPackedTangent> Tangents;
 TArray<FVector2f> Uvs;
 TArray<uint32> Indices;
 TArray<uint32> NearCut;
 FBox LocalBox = FBox(ForceInit);
 bool bVisible = true;
};

/**
 * Lightweight skinned-mesh renderer for AshenRig (RB_RIG_FAST_MESH=0 falls back
 * to UProceduralMeshComponent). Eliminates per-vertex FProcMeshVertex (104 B)
 * double-copies and avoids re-uploading static UV/color buffers on every frame.
 */
UCLASS()
class ASHEN02_API UAshenRigMeshComponent : public UMeshComponent {
 GENERATED_BODY()
public:
 UAshenRigMeshComponent(const FObjectInitializer& ObjectInitializer);

 void ClearAllSections();
 FAshenRigSection& EnsureSection(int32 SectionIndex);
 void FinalizeCreatedSection(int32 SectionIndex);
 void SetSectionVisible(int32 SectionIndex, bool bNewVisible);
 // Indices with the triangles at the lens made empty; no elements: the whole section.
 void SetNearCut(int32 SectionIndex, const TArray<uint32>& Left);
 void CommitUpdates(const TArray<int32, TInlineAllocator<16>>& DirtySections);

 virtual FPrimitiveSceneProxy* CreateSceneProxy() override;
 virtual int32 GetNumMaterials() const override { return Sections.Num(); }
 virtual FBoxSphereBounds CalcBounds(const FTransform& LocalToWorld) const override;

 TArray<FAshenRigSection> Sections;

private:
 void UpdateLocalBounds();
 FBoxSphereBounds LocalBounds = FBoxSphereBounds(ForceInit);
};
