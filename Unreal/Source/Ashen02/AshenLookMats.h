#pragma once

#include "Components/StaticMeshComponent.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "UObject/StrongObjectPtr.h"
#include "UObject/UObjectGlobals.h"

// Swaps L00 material slots for the /Game/L00Look instances of the same name
// (Tools/l00_look_mats.sh). Without them, or with RB_LOOK_MATS=0, nothing
// changes. Water, terrain blends and the Lab/L01 materials are left alone.
namespace Ashen
{
class FLookMats
{
public:
    void Apply(UStaticMeshComponent* Component)
    {
        if (!Enabled || !Component)
            return;
        for (int32 I = 0; I < Component->GetNumMaterials(); ++I)
        {
            const UMaterialInterface* Old = Component->GetMaterial(I);
            if (!Old || !Old->GetPathName().StartsWith(TEXT("/Game/L00")))
                continue;
            const FString Name = Old->GetName();
            if (Name.EndsWith(TEXT("_Blend")) || Name.Contains(TEXT("water")) || Name.StartsWith(TEXT("M_Hide")))
                continue;
            if (UMaterialInterface* New = Find(Name))
            {
                Component->SetMaterial(I, New);
                ++Replaced;
            }
        }
    }
    int32 Replaced = 0;
    void Release() { Cache.Reset(); }

private:
    // Scenes also load long after start, so the cache itself must hold them.
    UMaterialInterface* Find(const FString& Name)
    {
        if (const TStrongObjectPtr<UMaterialInterface>* Known = Cache.Find(Name))
            return Known->Get();
        const FString Path = FString::Printf(TEXT("/Game/L00Look/Instances/%s.%s"), *Name, *Name);
        UMaterialInterface* New = LoadObject<UMaterialInterface>(nullptr, *Path, nullptr, LOAD_NoWarn | LOAD_Quiet);
        Cache.Add(Name, TStrongObjectPtr<UMaterialInterface>(New));
        return New;
    }
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Cache;
    const bool Enabled = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_MATS")) != TEXT("0");
};
}
