#pragma once

#include "CoreMinimal.h"
#include "AshenGeneration.h"
#include "HAL/PlatformMisc.h"

namespace Ashen {

// The campaign maps of Bridge/maps.h, in the order of the AR04 map number.
constexpr int32 MapCount=int32(AshenMapCount);
struct FMapRow {const TCHAR* Name;const TCHAR* Tag;bool Ready,Day;};
inline const FMapRow& MapRow(uint32 Map){
 static const FMapRow Rows[]={
#define ASHEN_MAP(Name,Tag,Mark,Folder,Ready,Living,Day) {TEXT(Name),TEXT(Tag),Ready!=0,Day!=0},
#include "../../../Bridge/maps.h"
#undef ASHEN_MAP
 };
 static_assert(UE_ARRAY_COUNT(Rows)==MapCount);
 return Rows[Map<uint32(MapCount)?Map:0];
}
inline const TCHAR* MapName(uint32 Map){return MapRow(Map).Name;}
// Prefix of the map's own data: Private/<Tag>*, /Game/<Tag>*.
inline const TCHAR* MapTag(uint32 Map){return MapRow(Map).Tag;}
// False: the map has no UE data yet; it is announced, never loaded.
inline bool MapReady(uint32 Map){return Map<uint32(MapCount)&&MapRow(Map).Ready;}
// Number of a map by its full name, as in saves, or INDEX_NONE.
inline int32 MapNumber(const FString& Name){
 for(int32 I=0;I<MapCount;I++)if(Name.Equals(MapName(I),ESearchCase::IgnoreCase))return I;
 return INDEX_NONE;
}
// Map that owns an asset path such as /Game/L01Materials/..., or INDEX_NONE.
// The longest tag wins: /Game/L02B1Look belongs to L02_B1, not to L02_A.
inline int32 MapOf(const FString& Path){
 static const FString Root=TEXT("/Game/");
 if(!Path.StartsWith(Root))return INDEX_NONE;
 int32 Best=INDEX_NONE,Length=0;
 for(int32 I=0;I<MapCount;I++){
  const TCHAR* Tag=MapTag(I);const int32 N=FCString::Strlen(Tag);
  if(N>Length&&FCString::Strnicmp(*Path+Root.Len(),Tag,N)==0){Best=I;Length=N;}
 }
 return Best;
}
// Blood, weapon marks and event effects on the maps after L00. RB_LATER_FX=0
// (also read by Bridge/campaign.py) keeps them on L00 only.
inline bool HasFightFx(uint32 Map){
 static const bool Later=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LATER_FX"))!=TEXT("0");
 return Map==0||(Later&&Map<uint32(MapCount));
}

}
