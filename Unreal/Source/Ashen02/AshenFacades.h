#pragma once

#include "Engine/StaticMesh.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformTime.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "UObject/UObjectGlobals.h"
#include "AshenMaps.h"

// Sectors whose painted windows, doors, arches and mouldings are real bodies
// (/Game/<Tag>Facades, Tools/facades.sh). Each takes the place of the same sector
// of <Tag>Materials or <Tag>Walls, whose relief it already contains.
// RB_FACADES=0, or a map without that folder, leaves everything as it was.
namespace Ashen
{
inline UStaticMesh* FacadeMesh(const FString& Path, int32 Map, int32& Count, double& Ms)
{
    static const bool Enabled = FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FACADES")) != TEXT("0");
    if (!Enabled || !Path.Contains(TEXT("Stone/")))
        return nullptr;
    const FString Name = FPaths::GetBaseFilename(Path);
    const FString Package = FString::Printf(TEXT("/Game/%sFacades/%s"), MapTag(Map), *Name);
    if (!FPackageName::DoesPackageExist(Package))
        return nullptr;
    const double Start = FPlatformTime::Seconds();
    UStaticMesh* Mesh = LoadObject<UStaticMesh>(nullptr, *(Package + TEXT(".") + Name), nullptr, LOAD_NoWarn | LOAD_Quiet | LOAD_NoRedirects);
    Ms += 1000. * (FPlatformTime::Seconds() - Start);
    Count += Mesh != nullptr;
    return Mesh;
}
}
