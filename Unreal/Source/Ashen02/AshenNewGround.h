#pragma once

#include "Components/InstancedStaticMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformTime.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Templates/Function.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UObjectGlobals.h"
#include "AshenMaps.h"
#include "AshenTracks.h"

// Roads, earth and bone floors with real relief (Tools/new_ground.sh), laid on the
// collision of Source to 3 cm. Private/NewGround/<Tag>/spec.json names for each
// sector the mesh and the material slots it stands in for; the slots are hidden,
// everything else of the sector stays, whichever version of it is drawn.
// Drawing only, no collision. RB_NEW_GROUND=0, or a map without that data,
// leaves everything as it was.
namespace Ashen
{
inline bool NewGroundOn(const FString& Base, int32 Map)
{
    static const bool Enabled = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NEW_GROUND")) != TEXT("0");
    return Enabled && IFileManager::Get().FileSize(*(Base / TEXT("NewGround") / MapTag(Map) / TEXT("ready.json"))) > 0;
}

// The plants of the map moved to the new surface, or the file given when it is
// newer: then Tools/new_ground.sh has to lay them again (RB_GROUND_ONLY=relay).
inline FString NewGroundPlants(const FString& Base, int32 Map, const FString& File)
{
    const FString Own = Base / TEXT("NewGround") / MapTag(Map) / TEXT("veg.bin");
    IFileManager& Files = IFileManager::Get();
    if (!NewGroundOn(Base, Map) || !FPaths::FileExists(Own))
        return File;
    if (Files.GetTimeStamp(*Own) >= Files.GetTimeStamp(*File))
        return Own;
    UE_LOG(LogTemp, Warning, TEXT("Reborn NewGround %s plants older than veg.bin, run RB_GROUND_ONLY=relay"), MapTag(Map));
    return File;
}

// Once the actors of the map stand and have their materials. Appends the new
// actors to Static, so switching scenes shows and hides them. NoSolid gets every actor
// that wears a new mesh: debris lands on the old sectors, and cooking a collision of
// these would only hold up the loading. Returns a line for the log.
inline FString LoadNewGround(UWorld* W, const FString& Base, int32 Map, TArray<AStaticMeshActor*>& Static,
                             TFunctionRef<void(AStaticMeshActor*)> NoSolid)
{
    if (!W || !NewGroundOn(Base, Map))
        return FString::Printf(TEXT("NewGround %s off"), MapTag(Map));
    const double Start = FPlatformTime::Seconds();
    const FString Tag = MapTag(Map), Root = TEXT("/Game/NewGround/");
    FString Text;
    TSharedPtr<FJsonObject> Spec;
    const TSharedPtr<FJsonObject>* Sectors = nullptr;
    UMaterialInterface* Hide = LoadObject<UMaterialInterface>(nullptr, *(Root + TEXT("M_Hide.M_Hide")), nullptr, LOAD_NoWarn | LOAD_Quiet);
    if (!Hide || !FFileHelper::LoadFileToString(Text, *(Base / TEXT("NewGround") / Tag / TEXT("spec.json"))) ||
        !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Spec) || !Spec.IsValid() ||
        !Spec->TryGetObjectField(TEXT("sectors"), Sectors))
        return FString::Printf(TEXT("NewGround %s no data"), *Tag);
    auto Load = [&](const FString& Name)
    {
        return LoadObject<UStaticMesh>(nullptr, *FString::Printf(TEXT("%s%s/%s.%s"), *Root, *Tag, *Name, *Name), nullptr, LOAD_NoWarn | LOAD_Quiet);
    };
    auto Swap = [](UStaticMeshComponent* C, UStaticMesh* M)
    {
        const auto Was = C->Mobility;
        C->SetMobility(EComponentMobility::Movable);
        C->SetStaticMesh(M);
        C->SetMobility(Was);
    };
    TSet<FString> Decals;
    const TArray<TSharedPtr<FJsonValue>>* Rows = nullptr;
    if (Spec->TryGetArrayField(TEXT("decals"), Rows))
        for (const auto& Row : *Rows)
            Decals.Add(Row->AsString());
    double Lower = 0.;
    Spec->TryGetNumberField(TEXT("lower"), Lower);

    TArray<AStaticMeshActor*> Added;
    int32 Count = 0, Slots = 0, Relaid = 0, Replaced = 0;
    TSet<FString> Done;
    for (AStaticMeshActor* A : Static)
    {
        UStaticMeshComponent* C = A ? A->GetStaticMeshComponent() : nullptr;
        const UStaticMesh* Old = C ? C->GetStaticMesh() : nullptr;
        if (!Old)
        {
            // Loose bones of the older floor: they follow the new, lower one.
            if (A && Lower > 0. && A->FindComponentByClass<UInstancedStaticMeshComponent>() && C)
            {
                TInlineComponentArray<UInstancedStaticMeshComponent*> Parts(A);
                for (UInstancedStaticMeshComponent* P : Parts)
                {
                    const auto Was = P->Mobility;
                    P->SetMobility(EComponentMobility::Movable);
                    P->AddWorldOffset(FVector(0, 0, -Lower));
                    P->SetMobility(Was);
                }
            }
            continue;
        }
        const FString Name = Old->GetName();
        if (Decals.Contains(Name))
        {
            if (UStaticMesh* M = Load(Name))
            {
                // The decal keeps the material it was given.
                UMaterialInterface* Look = C->GetMaterial(0);
                Swap(C, M);
                C->SetMaterial(0, Look);
                NoSolid(A);
                ++Relaid;
            }
            continue;
        }
        const TSharedPtr<FJsonObject>* Sector = nullptr;
        if (!(*Sectors)->TryGetObjectField(Name, Sector))
            continue;
        // The relief floors of an older import (L00Bones) give way as a whole.
        if (Old->GetPathName().Contains(TEXT("Bones")))
        {
            bool All = true;
            for (const FStaticMaterial& S : Old->GetStaticMaterials())
                All &= S.MaterialSlotName.ToString().Contains(TEXT("blend"));
            for (int32 I = 0; I < C->GetNumMaterials(); ++I)
                if (Old->GetStaticMaterials()[I].MaterialSlotName.ToString().Contains(TEXT("blend")))
                    C->SetMaterial(I, Hide);
            if (All)
                C->SetVisibility(false);
            ++Replaced;
            continue;
        }
        UStaticMesh* M = Done.Contains(Name) ? nullptr : Load((*Sector)->GetStringField(TEXT("mesh")));
        if (!M)
            continue;
        TSet<FString> Names;
        if ((*Sector)->TryGetArrayField(TEXT("hide"), Rows))
            for (const auto& Row : *Rows)
                Names.Add(Row->AsString());
        int32 Here = 0;
        for (int32 I = 0; I < C->GetNumMaterials(); ++I)
        {
            // Imported slots are called M_<name>, W_<name> or MI_<name>, whatever they wear now.
            const FString Slot = Old->GetStaticMaterials()[I].MaterialSlotName.ToString();
            if (Names.Contains(Slot.RightChop(Slot.StartsWith(TEXT("MI_")) ? 3 : 2)))
            {
                C->SetMaterial(I, Hide);
                ++Here;
            }
        }
        if (Here == 0)
            continue;
        AStaticMeshActor* New = W->SpawnActor<AStaticMeshActor>(A->GetActorLocation(), A->GetActorRotation());
        if (!New)
            continue;
        UStaticMeshComponent* N = New->GetStaticMeshComponent();
        N->SetMobility(EComponentMobility::Movable);
        New->SetActorEnableCollision(false);
        N->SetStaticMesh(M);
        FTracks::Get().Wear(N);
        // Weathering per map, as on the sector itself.
        const TArray<float>& Data = C->GetCustomPrimitiveData().Data;
        for (int32 I = 0; I < Data.Num(); ++I)
            N->SetCustomPrimitiveDataFloat(I, Data[I]);
        N->SetMobility(EComponentMobility::Static);
        New->SetActorHiddenInGame(A->IsHidden());
        NoSolid(New);
        Added.Add(New);
        Done.Add(Name);
        Slots += Here;
        ++Count;
    }
    Static.Append(Added);
    return FString::Printf(TEXT("NewGround %s sectors=%d/%d slots=%d decals=%d/%d older=%d load_ms=%.1f"), *Tag, Count, (*Sectors)->Values.Num(),
                           Slots, Relaid, Decals.Num(), Replaced, 1000. * (FPlatformTime::Seconds() - Start));
}
}
