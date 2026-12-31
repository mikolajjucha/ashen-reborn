#include "AshenMaterialLibrary.h"

#include "Engine/StaticMesh.h"
#include "Materials/MaterialInterface.h"
#include "MeshDescription.h"
#include "StaticMeshAttributes.h"

bool UAshenMaterialLibrary::EnsureNaniteUsage(UMaterialInterface* Material)
{
#if WITH_EDITOR
	if (!GIsEditor || !Material)
	{
		return false;
	}

	Material->SetMaterialUsage(MATUSAGE_Nanite);
	return Material->GetUsageByFlag(MATUSAGE_Nanite);
#else
	return false;
#endif
}

void UAshenMaterialLibrary::GetVertexAlphaRange(UStaticMesh* Mesh, float& Low, float& High)
{
	Low = High = 1.f;
#if WITH_EDITOR
	const FMeshDescription* Source = Mesh ? Mesh->GetMeshDescription(0) : nullptr;
	if (!Source || Source->VertexInstances().Num() == 0)
	{
		return;
	}
	const TVertexInstanceAttributesConstRef<FVector4f> Colors = FStaticMeshConstAttributes(*Source).GetVertexInstanceColors();
	if (!Colors.IsValid())
	{
		return;
	}
	High = 0.f;
	for (const FVertexInstanceID Id : Source->VertexInstances().GetElementIDs())
	{
		Low = FMath::Min(Low, Colors[Id].W);
		High = FMath::Max(High, Colors[Id].W);
	}
#endif
}
