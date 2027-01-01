#pragma once

#include "AshenMaps.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "DynamicRHI.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UObjectGlobals.h"

namespace Ashen {

// Shared rigid Nanite meshes. Only the lightweight closed backing and the
// untouched triangles from the masked material slots belong to a sector.
// ISMs live on that same actor so visibility and map unloading are automatic.
class FScans {
    using FJson = TSharedPtr<FJsonObject>;
    using FRows = TArray<TSharedPtr<FJsonValue>>;
    FJson Walls;
    bool Profile = false;

    static UStaticMesh* Load(const FString& Name) {
        const TCHAR* Folder = Name.StartsWith(TEXT("SM_dry_")) ? TEXT("/Game/Veg/") : TEXT("/Game/Skany/");
        return LoadObject<UStaticMesh>(nullptr, *FString::Printf(TEXT("%s%s.%s"), Folder, *Name, *Name),
                                       nullptr, LOAD_NoWarn | LOAD_Quiet | LOAD_NoRedirects);
    }
public:
    void Sample(uint32 Map) const {
        if (Profile && GFrameCounter % 5 == 0) {
            UE_LOG(LogTemp, Display, TEXT("SKGPU %u %lld %.4f"), Map,
                (long long)FDateTime::UtcNow().GetTicks(), FPlatformTime::ToMilliseconds(RHIGetGPUFrameCycles()));
        }
    }
    FScans() {
        Profile = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SCANS_PROFILE")) == TEXT("1");
        if (FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SCANS")) == TEXT("0")) return;
        const FString Base = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
        FString Text;
        if (!Base.IsEmpty() && FFileHelper::LoadFileToString(Text, *(Base/TEXT("Skany/table.json")),
                FFileHelper::EHashOptions::None, FILEREAD_Silent)) {
            FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Walls);
        }
    }

    template<class Spawn>
    void Wall(UStaticMeshComponent* Base, int32 Map, TArray<AStaticMeshActor*>& Actors, Spawn Make) const {
        if (!Walls.IsValid()) return;
        const UStaticMesh* Original = Base->GetStaticMesh();
        const FJson *Sector = nullptr, *Groups = nullptr;
        const FRows* Names = nullptr;
        if (!Walls->TryGetObjectField(Original->GetOutermost()->GetName(), Sector) ||
            !(*Sector)->TryGetArrayField(TEXT("slots"), Names) || Names->IsEmpty() ||
            !(*Sector)->TryGetObjectField(TEXT("instances"), Groups)) return;
        const FRows* Grade = nullptr;
        if (!(*Sector)->TryGetArrayField(TEXT("grade"), Grade) || Grade->Num() != 4) return;
        FLinearColor Tint;
        for (int32 I = 0; I < 4; ++I) {
            double Value;
            if (!(*Grade)[I]->TryGetNumber(Value) || !FMath::IsFinite(Value)) return;
            Tint.Component(I) = float(Value);
        }
        TArray<int32> Slots;
        for (const auto& Value : *Names) {
            FString Text;
            if (!Value->TryGetString(Text)) return;
            FName Name(*Text);
            int32 Slot = INDEX_NONE;
            const auto& Materials = Original->GetStaticMaterials();
            for (int32 I = 0; I < Materials.Num(); ++I) {
                if (Materials[I].MaterialSlotName == Name) {
                    if (Slot != INDEX_NONE) return;
                    Slot = I;
                }
            }
            if (Slot == INDEX_NONE) return;
            Slots.Add(Slot);
        }

        // Resolve every asset and transform before changing a single old slot.
        TMap<UStaticMesh*,TArray<FTransform>> Batches;
        UMaterialInterface* Dry = nullptr;
        int32 Count = 0;
        for (const auto& Pair : (*Groups)->Values) {
            if (FString(Pair.Key).StartsWith(TEXT("SM_dry_")) && !Dry) {
                Dry = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Veg/M_Veg.M_Veg"), nullptr, LOAD_NoWarn | LOAD_Quiet);
                if (!Dry) return;
            }
            const FRows* Rows = nullptr;
            UStaticMesh* Rock = Load(FString(Pair.Key));
            if (!Rock || !Pair.Value->TryGetArray(Rows) || Rows->IsEmpty() || !Rock->GetStaticMaterials().Num()) return;
            auto& Where = Batches.FindOrAdd(Rock);
            for (const auto& Value : *Rows) {
                const FRows* V = nullptr;
                if (!Value->TryGetArray(V) || V->Num() != 7) return;
                double D[7];
                for (int32 I = 0; I < 7; ++I)
                    if (!(*V)[I]->TryGetNumber(D[I]) || !FMath::IsFinite(D[I])) return;
                if (D[6] <= 0.) return;
                Where.Emplace(FRotator(D[3],D[4],D[5]).Quaternion(), FVector(D[0],D[1],D[2]), FVector(D[6]));
                ++Count;
            }
        }
        UStaticMesh* Mesh = Load(TEXT("SC_") + Original->GetName());
        const FString Path = FString::Printf(TEXT("/Game/%sWater/M_Hide.M_Hide"), MapTag(Map));
        auto* Hide = LoadObject<UMaterialInterface>(nullptr, *Path, nullptr, LOAD_NoWarn | LOAD_Quiet);
        if (!Mesh || !Hide || Mesh->GetStaticMaterials().IsEmpty() || !Count) return;
        for (const auto& Row : Mesh->GetStaticMaterials()) if (!Row.MaterialInterface) return;
        if (auto* A = Make(Mesh)) {
            for (const auto& Batch : Batches) {
                auto* C = NewObject<UInstancedStaticMeshComponent>(A);
                C->SetupAttachment(A->GetRootComponent());
                C->SetMobility(EComponentMobility::Static);
                C->SetStaticMesh(Batch.Key);
                C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
                C->SetCanEverAffectNavigation(false);
                if (Batch.Key->GetName().StartsWith(TEXT("SM_dry_"))) {
                    auto* Grass = UMaterialInstanceDynamic::Create(Dry, C);
                    Grass->SetScalarParameterValue(TEXT("FadeStart"), 2500.f);
                    Grass->SetScalarParameterValue(TEXT("FadeEnd"), 4200.f);
                    Grass->SetScalarParameterValue(TEXT("Root"), .5f);
                    Grass->SetScalarParameterValue(TEXT("Tip"), 1.42f);
                    Grass->SetScalarParameterValue(TEXT("Through"), .3f);
                    Grass->SetScalarParameterValue(TEXT("SwayAmp"), 2.f);
                    Grass->SetScalarParameterValue(TEXT("SwayEnd"), 2000.f);
                    Grass->SetVectorParameterValue(TEXT("Wind"), FLinearColor(.8f,.6f,0.f,0.f));
                    C->SetMaterial(0, Grass);
                    C->SetCastShadow(false);
                    C->SetCullDistances(4200, 4260);
                    C->SetNumCustomDataFloats(10);
                    TArray<float> Data;
                    for (const FTransform& Transform : Batch.Value) {
                        FVector3f P(Transform.GetTranslation());
                        Data.Append({.215f,.139f,.052f,P.X,P.Y,P.Z,.05f,1.f,0.f,0.f});
                    }
                    C->AddInstances(Batch.Value, false, false, false);
                    C->SetCustomData(0,Batch.Value.Num()-1,Data,false);
                } else {
                    auto* Surface = UMaterialInstanceDynamic::Create(C->GetMaterial(0), C);
                    Surface->SetVectorParameterValue(TEXT("Grade"), Tint);
                    Surface->SetScalarParameterValue(TEXT("Growth"), Tint.A);
                    C->SetMaterial(0, Surface);
                    const bool Chips = Batch.Key->GetName().StartsWith(TEXT("SC_spall_"));
                    if (Chips) {
                        C->SetNumCustomDataFloats(3);
                        C->SetCullDistances(2800, 2860);
                    }
                    C->AddInstances(Batch.Value, false, false, false);
                    if (Chips) {
                        // Each small stone shrinks into its own contact point before culling.
                        TArray<float> Pivots;
                        Pivots.Reserve(Batch.Value.Num()*3);
                        for (const FTransform& Transform : Batch.Value) {
                            FVector3f P(A->GetActorTransform().TransformPosition(Transform.GetTranslation()));
                            Pivots.Append({P.X, P.Y, P.Z});
                        }
                        C->SetCustomData(0, Batch.Value.Num()-1, Pivots, false);
                    }
                }
                C->RegisterComponent();
            }
            Actors.Add(A);
            for (int32 Slot : Slots) Base->SetMaterial(Slot, Hide);
            UE_LOG(LogTemp, Display, TEXT("Scans sector=%s slots=%d meshes=%d instances=%d"),
                *Original->GetName(), Slots.Num(), Batches.Num(), Count);
        }
    }
};
}
