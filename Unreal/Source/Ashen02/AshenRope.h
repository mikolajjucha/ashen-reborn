#pragma once

#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "HAL/PlatformMisc.h"

namespace Ashen {

// Twisted three-strand rope (Tools/l00_rope.py): one lay length, diameter one
// Source unit. RB_ROPE=0, or a missing asset, keeps the old stretched tubes.
inline UStaticMesh* RopeAsset(){
 if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ROPE"))==TEXT("0"))return nullptr;
 return LoadObject<UStaticMesh>(nullptr,TEXT("/Game/L00Rope/Rope/StaticMeshes/Rope.Rope"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
}

static constexpr double RopeLay=3.6*2.54; // cm of one template at diameter one

// Instances covering A..B; Diameter in Source units. Whole lays are stretched
// a little so the strands keep their proportion.
inline void RopeSpan(const FVector& A,const FVector& B,double Diameter,TArray<FTransform>& Out){
 const double Length=FVector::Dist(A,B);
 if(Length<=KINDA_SMALL_NUMBER||Diameter<=0.)return;
 const FVector Dir=(B-A)/Length;
 const FQuat Along=FQuat::FindBetweenNormals(FVector::UpVector,Dir);
 const int32 Count=FMath::Clamp(FMath::RoundToInt(Length/(RopeLay*Diameter)),1,1024);
 const double Step=Length/Count;
 for(int32 I=0;I<Count;++I)
  Out.Emplace(Along,A+Dir*(Step*(I+.5)),FVector(Diameter,Diameter,Step/RopeLay));
}

} // namespace Ashen
