// Real Slate pointer and key events from the console, so that a run without a
// keyboard can click the character sheet (AshenSheet.h). Used by tests only:
//  AshenSheet.Mouse move|down|up|double X Y [right]   (pixels of the viewport)
//  AshenSheet.Key Tab
#include "CoreMinimal.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Framework/Application/SlateApplication.h"
#include "HAL/IConsoleManager.h"
#include "Input/Events.h"
#include "InputCoreTypes.h"
#include "Slate/SceneViewport.h"
#include "Widgets/SViewport.h"

#if !UE_BUILD_SHIPPING
namespace {

void SheetMouse(const TArray<FString>& Args){
 if(Args.Num()<3||!GEngine||!GEngine->GameViewport||!FSlateApplication::IsInitialized())return;
 const TSharedPtr<SViewport> View=GEngine->GameViewport->GetGameViewportWidget();
 if(!View.IsValid())return;
 const FGeometry& G=View->GetTickSpaceGeometry();
 FVector2D Pixels(1.,1.);GEngine->GameViewport->GetViewportSize(Pixels);
 const FVector2D Local=FVector2D(FCString::Atod(*Args[1]),FCString::Atod(*Args[2]))*G.GetLocalSize()/Pixels;
 const FVector2D At=G.LocalToAbsolute(Local);
 const FKey Button=Args.Num()>3&&Args[3]==TEXT("right")?EKeys::RightMouseButton:EKeys::LeftMouseButton;
 static FVector2D Last=FVector2D::ZeroVector;
 FSlateApplication& App=FSlateApplication::Get();
 TSet<FKey> Down;
 const FString& What=Args[0];
 if(What!=TEXT("move")&&What!=TEXT("up"))Down.Add(Button);
 const FPointerEvent E(0u,0u,At,Last,Down,What==TEXT("move")?EKeys::Invalid:Button,0.f,FModifierKeysState());
 Last=At;
 // Slate repeats the system pointer's position every tick; move it along.
 App.SetCursorPos(At);
 bool Handled=false;
 if(What==TEXT("move"))Handled=App.ProcessMouseMoveEvent(E);
 else if(What==TEXT("down"))Handled=App.ProcessMouseButtonDownEvent(nullptr,E);
 else if(What==TEXT("double"))Handled=App.ProcessMouseButtonDoubleClickEvent(nullptr,E);
 else if(What==TEXT("up"))Handled=App.ProcessMouseButtonUpEvent(E);
 UE_LOG(LogTemp,Display,TEXT("Reborn SHEETTEST mouse %s %s %s handled=%d"),*What,*Args[1],*Args[2],Handled?1:0);
}

void SheetKey(const TArray<FString>& Args){
 if(Args.Num()<1||!FSlateApplication::IsInitialized())return;
 const FKey Key(*Args[0]);
 FSlateApplication& App=FSlateApplication::Get();
 App.SetAllUserFocusToGameViewport();
 const FKeyEvent E(Key,FModifierKeysState(),0u,false,0u,0u);
 const bool Down=!(Args.Num()>1&&Args[1]==TEXT("up"));
 const bool Handled=Down?App.ProcessKeyDownEvent(E):App.ProcessKeyUpEvent(E);
 UE_LOG(LogTemp,Display,TEXT("Reborn SHEETTEST key %s %s handled=%d"),*Args[0],Down?TEXT("down"):TEXT("up"),Handled?1:0);
}

FAutoConsoleCommand MouseCommand(TEXT("AshenSheet.Mouse"),TEXT("test: pointer event"),
 FConsoleCommandWithArgsDelegate::CreateStatic(&SheetMouse));
FAutoConsoleCommand KeyCommand(TEXT("AshenSheet.Key"),TEXT("test: key event"),
 FConsoleCommandWithArgsDelegate::CreateStatic(&SheetKey));
}
#endif
