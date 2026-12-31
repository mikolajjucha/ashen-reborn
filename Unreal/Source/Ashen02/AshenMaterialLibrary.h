#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "AshenMaterialLibrary.generated.h"

class UMaterialInterface;
class UStaticMesh;

UCLASS()
class ASHEN02_API UAshenMaterialLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	UFUNCTION(BlueprintCallable, Category = "Ashen|Materials")
	static bool EnsureNaniteUsage(UMaterialInterface* Material);

	/** Smallest and largest vertex alpha of the LOD 0 source geometry (1, 1 without colours). */
	UFUNCTION(BlueprintCallable, Category = "Ashen|Materials")
	static void GetVertexAlphaRange(UStaticMesh* Mesh, float& Low, float& High);
};
