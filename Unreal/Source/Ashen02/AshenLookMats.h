#pragma once

#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/Texture.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/StrongObjectPtr.h"
#include "UObject/UObjectGlobals.h"
#include "AshenMaps.h"
#include "AshenLightLib.h"

// Swaps material slots of /Game/<Tag>* for the /Game/<Tag>Look instances of the
// same name (L00: Tools/l00_look_mats.sh, later maps: Tools/map_look_mats.sh).
// Without them, or with RB_LOOK_MATS=0, nothing changes. RB_LOOK_MATS=L00 keeps
// only those of L00. Water, the Lab materials and L00 terrain blends are left alone.
//
// Entities, break parts and crates have other names and may move, so they get
// /Game/ObjLook instead (Tools/object_look.sh): one instance per game material,
// shared by all maps. Private/ObjLook/table.json says which imported material
// is which. RB_OBJECT_LOOK=0, or no table, keeps the imported ones.
namespace Ashen
{
// Only indexed materials have a joint variant. The stock packages and
// their users are untouched, including maps loaded after the first level.
class FJointLook
{
public:
    static const FJointLook& Get()
    {
        static FJointLook One;
        return One;
    }
    bool Enabled() const { return bEnabled; }
    UMaterialInterface* Find(const FString& Original) const
    {
        if (!bEnabled || !Names.Contains(Original))
            return nullptr;
        const FString Path = TEXT("/Game/JointLook/") + Original.RightChop(6) + TEXT(".") + FPaths::GetCleanFilename(Original);
        return LoadObject<UMaterialInterface>(nullptr, *Path, nullptr, LOAD_NoWarn | LOAD_Quiet);
    }
private:
    FJointLook()
    {
        if (!bEnabled)
            return;
        TArray<FString> Rows;
        const FString Base = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
        FFileHelper::LoadFileToStringArray(Rows, *(Base / TEXT("JointHeight/instances.txt")));
        for (const FString& Path : Rows)
            Names.Add(Path);
    }
    TSet<FString> Names;
    bool bEnabled = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_JOINT_LOOK")) != TEXT("0");
};

// Leaves of trees and bushes get a two sided foliage twin in /Game/LeafLook
// (Tools/leaf_look.sh). Only materials listed in Private/LeafLook/instances.txt
// change; trunks and branches keep theirs. RB_LEAF_LOOK=0 keeps the originals.
class FLeafLook
{
public:
    static FLeafLook& Get()
    {
        static FLeafLook One;
        return One;
    }
    bool Apply(UStaticMeshComponent* Component, int32 Slot, const UMaterialInterface* Old)
    {
        if (!Old || Names.IsEmpty())
            return false;
        const FString Path = Old->GetOutermost()->GetName();
        if (!Names.Contains(Path))
            return false;
        UMaterialInterface* New = nullptr;
        if (const TStrongObjectPtr<UMaterialInterface>* Known = Cache.Find(Path))
            New = Known->Get();
        else
        {
            New = LoadObject<UMaterialInterface>(nullptr, *(TEXT("/Game/LeafLook/") + Path.RightChop(6) + TEXT(".") +
                FPaths::GetCleanFilename(Path)), nullptr, LOAD_NoWarn | LOAD_Quiet);
            Cache.Add(Path, TStrongObjectPtr<UMaterialInterface>(New));
        }
        if (!New)
        {
            Missing.Add(Path);
            return false;
        }
        Component->SetMaterial(Slot, New);
        // The sway must not redraw shadow pages every frame, and stops far away.
        Component->ShadowCacheInvalidationBehavior = EShadowCacheInvalidationBehavior::Rigid;
        Component->SetWorldPositionOffsetDisableDistance(3000);
        ++Replaced;
        return true;
    }
    // For the log, once a map's objects are made; starts a new count.
    FString Summary()
    {
        FString Lost;
        for (const FString& Path : Missing)
            Lost += TEXT(" ") + FPaths::GetCleanFilename(Path);
        const FString Text = FString::Printf(TEXT("LeafLook materials replaced=%d missing=%d%s"), Replaced, Missing.Num(), *Lost);
        Replaced = 0;
        Missing.Reset();
        return Text;
    }
    void Release() { Cache.Reset(); }

private:
    FLeafLook()
    {
        if (FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LEAF_LOOK")) == TEXT("0"))
            return;
        TArray<FString> Rows;
        const FString Base = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
        FFileHelper::LoadFileToStringArray(Rows, *(Base / TEXT("LeafLook/instances.txt")));
        for (const FString& Path : Rows)
            Names.Add(Path);
    }
    int32 Replaced = 0;
    TSet<FString> Names, Missing;
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Cache;
};

class FObjectLook
{
public:
    static FObjectLook& Get()
    {
        static FObjectLook One;
        return One;
    }
    // The look of an imported material, or null. Moves: entities and parts;
    // otherwise only what the world itself needs (the burnt roof).
    UMaterialInterface* Find(const UMaterialInterface* Old, bool Moves)
    {
        if (!Enabled || !Old)
            return nullptr;
        const FString Path = Old->GetOutermost()->GetName();
        const FString* Name = Moves ? Objects.Find(Path) : nullptr;
        if (!Name)
            Name = World.Find(Path);
        if (!Name)
        {
            if (Moves && !Left.Contains(Path) && (Path.Contains(TEXT("Entities/")) || Path.Contains(TEXT("Break/"))))
                Missing.Add(Path);
            return nullptr;
        }
        UMaterialInterface* New = nullptr;
        if (const TStrongObjectPtr<UMaterialInterface>* Known = Cache.Find(*Name))
            New = Known->Get();
        else
        {
            New = FJointLook::Get().Find(TEXT("/Game/ObjLook/Instances/") + *Name);
            if (!New)
                New = LoadObject<UMaterialInterface>(nullptr, *FString::Printf(TEXT("/Game/ObjLook/Instances/%s.%s"), **Name, **Name),
                    nullptr, LOAD_NoWarn | LOAD_Quiet);
            Cache.Add(*Name, TStrongObjectPtr<UMaterialInterface>(New));
        }
        if (!New)
        {
            Missing.Add(Path);
            return nullptr;
        }
        // Parts appear suddenly: their textures must not pop in blurred.
        if (Path.Contains(TEXT("Break/")) || Path.Contains(TEXT("Gibs/")) || Path.Contains(TEXT("Shards/")))
        {
            TArray<UTexture*> Textures;
            New->GetUsedTextures(Textures);
            for (UTexture* Texture : Textures)
                if (Texture)
                    Texture->SetForceMipLevelsToBeResident(1.e9f);
        }
        ++Replaced;
        return New;
    }
    // For the log, once a map's objects are made; starts a new count.
    FString Summary()
    {
        FString Names;
        for (const FString& Path : Missing)
            Names += TEXT(" ") + FPaths::GetCleanFilename(Path);
        const FString Text = FString::Printf(TEXT("ObjLook objects replaced=%d missing=%d%s"), Replaced, Missing.Num(), *Names);
        Replaced = 0;
        Missing.Reset();
        // Ashen02.cpp logs this once per map.
        return Text + TEXT("; ") + FLeafLook::Get().Summary();
    }
    // Components still shown keep their materials by themselves.
    void Release() { Cache.Reset(); }

private:
    FObjectLook()
    {
        const FString Base = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
        const FString Mats = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_MATS"));
        FString Text;
        TSharedPtr<FJsonObject> Root;
        if (Mats == TEXT("0") || Mats == TEXT("L00") || FPlatformMisc::GetEnvironmentVariable(TEXT("RB_OBJECT_LOOK")) == TEXT("0") ||
            !FFileHelper::LoadFileToString(Text, *(Base / TEXT("ObjLook/table.json"))) ||
            !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid())
            return;
        auto Read = [&Root](const TCHAR* Key, TMap<FString, FString>& Out)
        {
            const TSharedPtr<FJsonObject>* Rows = nullptr;
            if (Root->TryGetObjectField(Key, Rows))
                for (const auto& Row : (*Rows)->Values)
                    Out.Add(FString(Row.Key), Row.Value->AsString());
        };
        Read(TEXT("objects"), Objects);
        Read(TEXT("world"), World);
        const TArray<TSharedPtr<FJsonValue>>* Rows = nullptr;
        if (Root->TryGetArrayField(TEXT("left"), Rows))
            for (const auto& Row : *Rows)
                Left.Add(Row->AsString());
        Enabled = Objects.Num() > 0;
    }
    bool Enabled = false;
    int32 Replaced = 0;
    TMap<FString, FString> Objects, World;
    TSet<FString> Left, Missing;
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Cache;
};

// Exact source packages, restricted to world surfaces and their stone debris. The index
// is generated by Tools/map_look_mats_surface.py. Old Look remains the fallback.
class FSurfaceLook
{
public:
    FSurfaceLook()
    {
        if (FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SURFACE")) == TEXT("0"))
            return;
        const FString Base = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
        TArray<FString> Rows;
        FFileHelper::LoadFileToStringArray(Rows, *(Base / TEXT("SurfaceLook/index.txt")));
        for (const FString& Row : Rows)
        {
            FString Source, Asset;
            if (Row.Split(TEXT("\t"), &Source, &Asset) && Source.StartsWith(TEXT("/Game/"))
                && Asset.StartsWith(TEXT("/Game/SurfaceLook/")))
                Paths.Add(Source, Asset);
        }
    }

    bool Apply(UStaticMeshComponent* Component, int32 Slot, const UMaterialInterface* Old)
    {
        if (!Old || Paths.IsEmpty())
            return false;
        const FString* Path = Paths.Find(Old->GetOutermost()->GetName());
        if (!Path)
            return false;
        auto* Cached = Loaded.Find(*Path);
        if (!Cached)
        {
            const FString Object = *Path + TEXT(".") + FPaths::GetCleanFilename(*Path);
            UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, *Object, nullptr, LOAD_NoWarn | LOAD_Quiet);
            if (!Material)
                UE_LOG(LogTemp, Warning, TEXT("SurfaceLook missing %s"), **Path);
            Cached = &Loaded.Add(*Path, TStrongObjectPtr<UMaterialInterface>(Material));
        }
        if (!Cached->Get())
            return false;
        Component->SetMaterial(Slot, Cached->Get());
        // These func_brush panels only switch visibility. They are spawned
        // with the entities, outside the static scene's weather-map pass.
        // Match the adjoining wall and leave movable brushes untouched.
        if (Path->StartsWith(TEXT("/Game/SurfaceLook/Masonry/")) && Old->GetName().StartsWith(TEXT("M_Brush_"))
            && FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MOSS")) != TEXT("0"))
        {
            const int32 Map = MapOf(Old->GetOutermost()->GetName());
            if (Map > 0)
            {
                const auto Lib = FLightLib::Get().Data(Map);
                FString Class;
                if (!Lib.IsValid() || !Lib->TryGetStringField(TEXT("class"), Class) || Class != TEXT("noc"))
                    Component->SetCustomPrimitiveDataFloat(4, float(Map));
            }
        }
        return true;
    }

    void Release() { Loaded.Reset(); }
private:
    TMap<FString, FString> Paths;
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Loaded;
};

// Wood and straw that are too bright, too orange or nearly black in the game's
// own pictures (Tools/object_tone.py, Private/ObjLook/tone.json: asset -> gain,
// tint r g b, grain, metal). Any map, no import. RB_TONE=0 keeps the plain Look.
class FLookTone
{
public:
    static FLookTone& Get()
    {
        static FLookTone One;
        return One;
    }
    void Apply(UStaticMeshComponent* Component)
    {
        for (int32 I = 0; Rows.Num() && I < Component->GetNumMaterials(); ++I)
        {
            UMaterialInterface* Old = Component->GetMaterial(I);
            if (!Old)
                continue;
            const FString Path = Old->GetOutermost()->GetName().Replace(TEXT("/Game/JointLook/"), TEXT("/Game/"));
            const TArray<float>* Row = Rows.Find(Path);
            if (!Row)
                continue;
            TStrongObjectPtr<UMaterialInterface>& New = Cache.FindOrAdd(Old->GetPathName());
            if (!New.IsValid())
            {
                auto* Copy = UMaterialInstanceDynamic::Create(Old, GetTransientPackage());
                float Value = 0.f;
                FLinearColor Tint;
                if (Old->GetScalarParameterValue(FHashedMaterialParameterInfo(TEXT("Gain")), Value))
                    Copy->SetScalarParameterValue(TEXT("Gain"), Value * (*Row)[0]);
                if (Old->GetVectorParameterValue(FHashedMaterialParameterInfo(TEXT("Tint")), Tint))
                    Copy->SetVectorParameterValue(TEXT("Tint"), Tint * FLinearColor((*Row)[1], (*Row)[2], (*Row)[3], 1.f));
                for (const TCHAR* Name : {TEXT("DetailNormal"), TEXT("ToneAmount")})
                    if (Old->GetScalarParameterValue(FHashedMaterialParameterInfo(Name), Value))
                        Copy->SetScalarParameterValue(Name, Value * (*Row)[4]);
                if (Old->GetScalarParameterValue(FHashedMaterialParameterInfo(TEXT("Metal")), Value))
                    Copy->SetScalarParameterValue(TEXT("Metal"), Value * (*Row)[5]);
                New = TStrongObjectPtr<UMaterialInterface>(Copy);
            }
            Component->SetMaterial(I, New.Get());
        }
    }
    void Release() { Cache.Reset(); }

private:
    FLookTone()
    {
        FString Text;
        TSharedPtr<FJsonObject> Root;
        if (FPlatformMisc::GetEnvironmentVariable(TEXT("RB_TONE")) == TEXT("0") ||
            !FFileHelper::LoadFileToString(Text, *(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE")) / TEXT("ObjLook/tone.json"))) ||
            !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid())
            return;
        for (const auto& Pair : Root->Values)
        {
            TArray<float> Numbers;
            if (Pair.Value->Type == EJson::Array)
                for (const auto& Number : Pair.Value->AsArray())
                    Numbers.Add(Number->AsNumber());
            if (Numbers.Num() == 6)
                Rows.Add(FString(Pair.Key), Numbers);
        }
        UE_LOG(LogTemp, Display, TEXT("LookTone rows=%d"), Rows.Num());
    }
    TMap<FString, TArray<float>> Rows;
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Cache;
};

class FLookMats
{
public:
    // Moves: an entity or a part, not a piece of the map itself.
    void Apply(UStaticMeshComponent* Component, bool Moves = false)
    {
        if (!Component)
            return;
        for (int32 I = 0; I < Component->GetNumMaterials(); ++I)
        {
            const UMaterialInterface* Old = Component->GetMaterial(I);
            // Leaves have their own switch, also with RB_LOOK_MATS=0.
            if (FLeafLook::Get().Apply(Component, I, Old) || !Enabled)
                continue;
            // The BSP swaps intact and cracked sections through func_brush.
            // Only indexed brush and rock debris packages enter the moving pass.
            if (Old && (!Moves || Old->GetName().StartsWith(TEXT("M_Brush_")) || Old->GetName().StartsWith(TEXT("M_Break_"))) &&
                (!OnlyL00 || MapOf(Old->GetPathName()) == 0) && Surface.Apply(Component, I, Old))
            {
                ++Replaced;
                continue;
            }
            if (UMaterialInterface* Object = FObjectLook::Get().Find(Old, Moves))
            {
                Component->SetMaterial(I, Object);
                continue;
            }
            if (Old && !OnlyL00 && FJointLook::Get().Enabled() &&
                Old->GetOutermost()->GetName().StartsWith(TEXT("/Game/SharedMats/")))
            {
                const FString Path = Old->GetOutermost()->GetName();
                if (!Cache.Contains(Path))
                    Cache.Add(Path, TStrongObjectPtr<UMaterialInterface>(FJointLook::Get().Find(Path)));
                if (UMaterialInterface* Material = Cache.FindChecked(Path).Get())
                {
                    Component->SetMaterial(I, Material);
                    ++Replaced;
                }
                continue;
            }
            const int32 Map = Old ? MapOf(Old->GetPathName()) : INDEX_NONE;
            if (Map == INDEX_NONE || (Map > 0 && OnlyL00))
                continue;
            const FString Name = Old->GetName();
            if ((Map == 0 && Name.EndsWith(TEXT("_Blend"))) || Name.Contains(TEXT("water")) || Name.StartsWith(TEXT("M_Hide")))
                continue;
            if (UMaterialInterface* New = Find(Map, Name))
            {
                Component->SetMaterial(I, New);
                ++Replaced;
            }
        }
        if (Enabled && !OnlyL00)
            FLookTone::Get().Apply(Component);
    }
    int32 Replaced = 0;
    // Relief floors added after the initial material pass have their own
    // vertex-colour blend. Do not send them through the ordinary Look path.
    void ApplyRelief(UStaticMeshComponent* Component)
    {
        if (Enabled && Component)
            for (int32 I = 0; I < Component->GetNumMaterials(); ++I)
                Surface.Apply(Component, I, Component->GetMaterial(I));
    }
    void Release() { FLookTone::Get().Release(); Cache.Reset(); Surface.Release(); FObjectLook::Get().Release(); FLeafLook::Get().Release(); }
    // The map was left: its materials may go.
    void Release(int32 Map)
    {
        for (auto It = Cache.CreateIterator(); It; ++It)
            if (MapOf(It->Key) == Map || It->Key.StartsWith(TEXT("/Game/SharedMats/")))
                It.RemoveCurrent();
        Surface.Release();
        FLookTone::Get().Release();
        FObjectLook::Get().Release();
        FLeafLook::Get().Release();
    }

private:
    FSurfaceLook Surface;
    // Scenes also load long after start, so the cache itself must hold them.
    UMaterialInterface* Find(int32 Map, const FString& Name)
    {
        const FString Path = FString::Printf(TEXT("/Game/%sLook/Instances/%s.%s"), MapTag(Map), *Name, *Name);
        if (const TStrongObjectPtr<UMaterialInterface>* Known = Cache.Find(Path))
            return Known->Get();
        UMaterialInterface* New = FJointLook::Get().Find(FString::Printf(TEXT("/Game/%sLook/Instances/%s"), MapTag(Map), *Name));
        // L02_A did not have a Look library before the joint import.
        if (!New && (FJointLook::Get().Enabled() || FCString::Strcmp(MapTag(Map), TEXT("L02")) != 0))
            New = LoadObject<UMaterialInterface>(nullptr, *Path, nullptr, LOAD_NoWarn | LOAD_Quiet);
        Cache.Add(Path, TStrongObjectPtr<UMaterialInterface>(New));
        return New;
    }
    TMap<FString, TStrongObjectPtr<UMaterialInterface>> Cache;
    const bool Enabled = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_MATS")) != TEXT("0");
    const bool OnlyL00 = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_MATS")) == TEXT("L00");
};
}
