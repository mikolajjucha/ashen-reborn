#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "AshenTerrainImport.generated.h"

class UStaticMesh;

UCLASS()
class ASHEN02_API UAshenTerrainImport : public UBlueprintFunctionLibrary
{
    GENERATED_BODY()
public:
    /** Editor-only import of corrected Source displacement indices or projected decals. */
    UFUNCTION(BlueprintCallable, Category = "Ashen|Import")
    static int32 ImportGrid(UStaticMesh* Mesh, const FString& File);
};
