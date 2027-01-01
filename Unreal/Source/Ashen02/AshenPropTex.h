#pragma once

#include "Components/StaticMeshComponent.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "UObject/StrongObjectPtr.h"
#include "UObject/UObjectGlobals.h"
#include "AshenMaps.h"

// Swaps close-up props of a map for the sharper /Game/<Tag>PropTex instances
// (Tools/l00_prop_tex.sh; so far only L00 has them). Call after FLookMats: instances are named after the
// full path of the material they refine. Without them, or with RB_PROP_TEX=0,
// nothing changes.
namespace Ashen
{
class FPropTex
{
public:
    void Apply(UStaticMeshComponent* Component)
    {
        if (!Enabled || !Component)
            return;
        for (int32 I = 0; I < Component->GetNumMaterials(); ++I)
        {
            const UMaterialInterface* Old = Component->GetMaterial(I);
            if (!Old)
                continue;
            FString Name = Old->GetOutermost()->GetName();
            const int32 Map = MapOf(Name);
            if (Map == INDEX_NONE || !Name.RemoveFromStart(TEXT("/Game/")))
                continue;
            Name.ReplaceCharInline(TEXT('/'), TEXT('_'));
            if (UMaterialInterface* New = Find(Map, Name))
            {
                Component->SetMaterial(I, New);
                ++Replaced;
            }
        }
    }
    int32 Replaced = 0;
    void Release() { Cache.Reset(); }
    // The map was left: its materials may go.
    void Release(int32 Map)
    {
        for (auto It = Cache.CreateIterator(); It; ++It)
            if (MapOf(TEXT("/Game/") + It->Key) == Map)
                It.RemoveCurrent();
    }

private:
    // Scenes also load long after start, so the cache itself must hold them.
    UMaterialInterface* Find(int32 Map, const FString& Name)
    {
        if (const TStrongObjectPtr<UMaterialInterface>* Known = Cache.Find(Name))
            return Known->Get();
        const FString Path = FString::Printf(TEXT("/Game/%sPropTex/Instances/%s.%s"), MapTag(Map), *Name, *Name);
        UMaterialInterface* New = LoadObject<UMaterialInterface>(nullptr, *Path, nullptr, LOAD_NoWarn | LOAD_Quiet);
        Cache.Add(Name, TStrongObjectPtr<UMaterialInterface>(New));
        return New;
    }
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Cache;
    const bool Enabled = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PROP_TEX")) != TEXT("0");
};
}
