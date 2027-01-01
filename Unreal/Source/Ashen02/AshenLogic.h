// RB_UE_LOGIC=1: map logic computed in UE in the shadow of Source. Follows the
// hidden game's console.log, changes nothing in the game or the picture, and
// writes how far both agree to logic.txt of the run. Default off.
// RB_LOGIC_LOG overrides the log path (else $RB_HOST/game/ashen_r2/console.log).
#pragma once
#include "CoreMinimal.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformFileManager.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "AshenLogicShadow.h"

struct FAshenLogic
{
    static constexpr int32 Chunk=1<<18;        // bytes of log per frame at most

    TUniquePtr<AshenLogic::Shadow>Shadow;
    TUniquePtr<IFileHandle>File;
    FString Path,Report,MapDir;
    std::string Rest;
    int64 Offset=0;
    double Retry=0;

    void Open(const FString&Base,const FString&Out)
    {
        if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_LOGIC"))!=TEXT("1"))return;
        Path=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOGIC_LOG"));
        const FString Host=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HOST"));
        if(Path.IsEmpty()&&!Host.IsEmpty())Path=Host/TEXT("game/ashen_r2/console.log");
        MapDir=Base/TEXT("Logic");Report=Out/TEXT("logic.txt");
        if(Path.IsEmpty()||!IFileManager::Get().DirectoryExists(*MapDir))
        {
            UE_LOG(LogTemp,Warning,TEXT("LOGIC off: no console log path or no %s"),*MapDir);return;
        }
        // A log left from an earlier session is not ours: start at its end. The
        // game moves it aside and the shorter new file restarts from zero.
        const FDateTime Stamp=IFileManager::Get().GetTimeStamp(*Path);
        if(Stamp!=FDateTime::MinValue()&&(FDateTime::UtcNow()-Stamp).GetTotalSeconds()>120)
            Offset=IFileManager::Get().FileSize(*Path);
        Start();
        UE_LOG(LogTemp,Display,TEXT("LOGIC shadow on: %s"),*Path);
    }

    void Start()
    {
        Shadow=MakeUnique<AshenLogic::Shadow>();Rest.clear();
        Shadow->ReadMap=[Dir=MapDir](const std::string&Map,std::string&Data)
        {
            TArray<uint8>Bytes;
            if(!FFileHelper::LoadFileToArray(Bytes,*(Dir/(FString(UTF8_TO_TCHAR(Map.c_str()))+TEXT(".lg")))))return false;
            Data.assign(reinterpret_cast<const char*>(Bytes.GetData()),Bytes.Num());return true;
        };
        Shadow->OnScore=[Where=Report](const AshenLogic::Score&S)
        {
            const FString Line=FString::Printf(
                TEXT("LOGIC map=%s kind=\"%s\" seconds=%.0f computed=%d/%d missing=%d extra=%d outputs=%d/%d near2=%d doors=%d unknown=%d"),
                UTF8_TO_TCHAR(S.Map.c_str()),UTF8_TO_TCHAR(S.Kind.c_str()),S.Ticks*AshenLogic::TickSeconds,
                S.Matched,S.Computable,S.Missing,S.Extra,S.OutputsMatched,S.Outputs,S.Near,int(S.DoorShift.size()),S.Unknown);
            UE_LOG(LogTemp,Display,TEXT("%s"),*Line);
            FString Text=Line+LINE_TERMINATOR;
            for(const auto&K:S.Lost)Text+=FString::Printf(TEXT("  missing %dx %s%s"),K.second,UTF8_TO_TCHAR(K.first.c_str()),LINE_TERMINATOR);
            for(const auto&K:S.Surplus)Text+=FString::Printf(TEXT("  extra %dx %s%s"),K.second,UTF8_TO_TCHAR(K.first.c_str()),LINE_TERMINATOR);
            FFileHelper::SaveStringToFile(Text,*Where,FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM,
                &IFileManager::Get(),FILEWRITE_Append);
        };
    }

    void Tick(double Now)
    {
        if(!Shadow)return;
        const int64 Size=IFileManager::Get().FileSize(*Path);
        if(Size<0){File.Reset();return;}
        if(Size<Offset){Shadow->Finish();File.Reset();Offset=0;Start();}
        if(Size==Offset)return;
        if(!File)
        {
            if(Now<Retry)return;
            Retry=Now+1;
            File.Reset(FPlatformFileManager::Get().GetPlatformFile().OpenRead(*Path,true));
            if(!File)return;
        }
        const int32 Count=int32(FMath::Min<int64>(Size-Offset,Chunk));
        TArray<uint8>Bytes;Bytes.SetNumUninitialized(Count);
        if(!File->Seek(Offset)||!File->Read(Bytes.GetData(),Count)){File.Reset();return;}
        Offset+=Count;
        Rest.append(reinterpret_cast<const char*>(Bytes.GetData()),Count);
        size_t From=0;
        for(size_t At;(At=Rest.find('\n',From))!=std::string::npos;From=At+1)
            Shadow->Feed(Rest.substr(From,At-From));
        Rest.erase(0,From);
    }

    void Close()
    {
        if(Shadow)Shadow->Finish();
        Shadow.Reset();File.Reset();
    }
};
