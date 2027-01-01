#pragma once

#include "CoreMinimal.h"
#include "AshenBackdrop.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "Camera/PlayerCameraManager.h"
#include "Common/UdpSocketBuilder.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "EngineUtils.h"
#include "Framework/Application/SlateApplication.h"
#include "GameFramework/PlayerController.h"
#include "SocketSubsystem.h"
#include "Sockets.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Text/STextBlock.h"
#include "AshenUiLayout.h"
#include "AshenVoidScene.h"

namespace Ashen {

// Cutscenes of the Source game. The camera itself comes with AR04; SC01 from
// Bridge/scenes.py (UDP 28029) adds what a scene needs on top of it: field of
// view, screen fade, captions and "no HUD". <4sIIII f 4f H> magic, q, map,
// generation, flags (1 cinematic, 2 camera away from the player, 4 only sky in
// sight: hide the level), fov, r g b a, caption bytes; then UTF-8 text. RB_SCENES=0 disables the module.
class FSceneFx {
 struct FState{
  uint32 Q=0,Map=0,Generation=0,Flags=0;
  float Fov=0.f;
  FLinearColor Fade=FLinearColor(0,0,0,0);
  FString Text;
 } State;
 static constexpr int32 HeaderSize=42;
 FSocket* Socket=nullptr;
 bool Has=false,Zoomed=false,WasCinematic=false,HasLastEye=false;
 FDelegateHandle Backdrop;
 float DefaultFov=0.f,AppliedU=0.f;
 FVector2D AppliedView=FVector2D::ZeroVector;
 FVector LastEye=FVector::ZeroVector;
 FString Shown;
 TSharedPtr<SBorder> FadePanel;
 TSharedPtr<SOverlay> CaptionRoot;
 TSharedPtr<SBorder> CaptionPanel;
 TSharedPtr<SBox> CaptionBox;
 TSharedPtr<STextBlock> CaptionText;

 TArray<TWeakObjectPtr<UStaticMeshComponent>> Hidden;
 bool LevelHidden=false;
 FVoidScene Void;

 // Source never draws the level through the sky walls of a scene room. The
 // modules own visibility; this component flag is otherwise set only by Suppress
 // in Ashen02.cpp, every frame, for the old hands and NPC models.
 int32 HideLevel(UWorld* W,const FVector& Eye,bool Hide){
  LevelHidden=Hide;
  if(!Hide){
   for(const auto& C:Hidden)if(C.IsValid())C->SetHiddenInGame(false);
   Hidden.Reset();return 0;
  }
  for(TActorIterator<AActor> It(W);It;++It){
   TInlineComponentArray<UStaticMeshComponent*> Parts(*It);
   for(auto* C:Parts){
    if(C->bHiddenInGame)continue;
    const FBox Box=C->Bounds.GetBox();
    // Smoke and other instanced sprites reach from the level into the room.
    const bool Mine=C->IsA<UInstancedStaticMeshComponent>()?Box.ExpandBy(300.f).IsInside(Eye):
                    FVector::DistSquared(Box.GetCenter(),Eye)<FMath::Square(800.f);
    if(!Mine){C->SetHiddenInGame(true);Hidden.Add(C);}
   }
  }
  return Hidden.Num();
 }
 static bool Decode(const uint8* Raw,int32 N,FState& Out){
  if(N<HeaderSize||FMemory::Memcmp(Raw,"SC01",4)!=0)return false;
  FState S;float F[5];uint16 Bytes=0;
  FMemory::Memcpy(&S.Q,Raw+4,4);FMemory::Memcpy(&S.Map,Raw+8,4);
  FMemory::Memcpy(&S.Generation,Raw+12,4);FMemory::Memcpy(&S.Flags,Raw+16,4);
  FMemory::Memcpy(F,Raw+20,20);FMemory::Memcpy(&Bytes,Raw+40,2);
  if(N!=HeaderSize+int32(Bytes)||(S.Flags&~7u))return false;
  for(float V:F)if(!FMath::IsFinite(V))return false;
  if(F[0]!=0.f&&(F[0]<2.f||F[0]>170.f))return false;
  S.Fov=F[0];
  S.Fade=FLinearColor(FMath::Clamp(F[1],0.f,1.f),FMath::Clamp(F[2],0.f,1.f),
                      FMath::Clamp(F[3],0.f,1.f),FMath::Clamp(F[4],0.f,1.f));
  const FUTF8ToTCHAR Text(reinterpret_cast<const ANSICHAR*>(Raw+HeaderSize),Bytes);
  S.Text=FString::ConstructFromPtrSize(Text.Get(),Text.Length());
  Out=MoveTemp(S);return true;
 }
 void SetCaption(const FString& Text){
  if(!CaptionRoot.IsValid())return;
  if(Text!=Shown){Shown=Text;CaptionText->SetText(FText::FromString(Text));}
  CaptionRoot->SetVisibility(Text.IsEmpty()?EVisibility::Collapsed:EVisibility::HitTestInvisible);
  if(Text.IsEmpty())return;
  // Positioned strictly inside FUiLayout::SubtitleRect (reserved bottom-centre lane).
  const FVector2D Local=FUiConfig::ViewportLocalSize(CaptionRoot);
  const FUiLayout L=FUiLayout::Compute(Local);
  if(FMath::Abs(L.U-AppliedU)<.005f&&FVector2D::DistSquared(Local,AppliedView)<1.)return;
  AppliedU=L.U;AppliedView=Local;
  const float PadX=18.f*L.U,PadY=8.f*L.U;
  CaptionText->SetFont(FUiFont::Get(18.f,L.U,false));
  CaptionText->SetWrapTextAt(FMath::Max(200.f,float(L.SubtitleRect.GetSize().X)-2.f*PadX));
  CaptionText->SetShadowOffset(FVector2D(FMath::Max(1.f,1.4f*L.U),FMath::Max(1.f,1.4f*L.U)));
  CaptionPanel->SetPadding(FMargin(PadX,PadY));
  const float BottomPad=FMath::Max(0.f,float(Local.Y-L.SubtitleRect.Max.Y));
  CaptionBox->SetPadding(FMargin(0.f,0.f,0.f,BottomPad));
  CaptionBox->SetMaxDesiredHeight(float(L.SubtitleRect.GetSize().Y)+BottomPad);
 }
public:
 void Create(const FString& Base=FString()){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SCENES"))==TEXT("0")||!GEngine||!GEngine->GameViewport||FadePanel.IsValid())return;
  Socket=FUdpSocketBuilder(TEXT("Ashen-Scenes")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,28029)).WithReceiveBufferSize(65536).Build();
  if(!Socket)return;
  FUiFont::Init(Base);
  // Under the status panel (100) and the HUD (103), like the game's own fade.
  FadePanel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0,0,0,0)).Visibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(FadePanel.ToSharedRef(),99);
  CaptionText=SNew(STextBlock).Justification(ETextJustify::Center)
   .Font(FUiFont::Get(18.f,1.f,false)).WrapTextAt(904.f)
   .ColorAndOpacity(FUiPalette::Text(0.98f))
   .ShadowOffset(FVector2D(1.4f,1.4f)).ShadowColorAndOpacity(FUiPalette::Shadow(0.95f));
  CaptionPanel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FUiPalette::Bg(0.56f)).Padding(FMargin(18.f,8.f))[CaptionText.ToSharedRef()];
  CaptionBox=SNew(SBox).Padding(FMargin(0.f,0.f,0.f,24.f))[CaptionPanel.ToSharedRef()];
  CaptionRoot=SNew(SOverlay)
   +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Bottom)[CaptionBox.ToSharedRef()];
  CaptionRoot->SetVisibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(CaptionRoot.ToSharedRef(),102);
  Backdrop=BackdropBegan().AddRaw(this,&FSceneFx::Leave);
 }
 // The game was left for the main menu in the middle of a scene.
 void Leave(ACameraActor* Cam){
  Has=WasCinematic=HasLastEye=false;
  if(LevelHidden)HideLevel(nullptr,FVector::ZeroVector,false);
  Void.End();
  if(Zoomed&&Cam&&DefaultFov>0.f)Cam->GetCameraComponent()->SetFieldOfView(DefaultFov);
  Zoomed=false;
  if(FadePanel.IsValid())FadePanel->SetVisibility(EVisibility::Collapsed);
  SetCaption(FString());
 }
 void Destroy(){
  BackdropBegan().Remove(Backdrop);Backdrop.Reset();
  Void.End();
  if(GEngine&&GEngine->GameViewport){
   if(FadePanel.IsValid())GEngine->GameViewport->RemoveViewportWidgetContent(FadePanel.ToSharedRef());
   if(CaptionRoot.IsValid())GEngine->GameViewport->RemoveViewportWidgetContent(CaptionRoot.ToSharedRef());
  }
  FadePanel.Reset();CaptionRoot.Reset();AppliedU=0.f;AppliedView=FVector2D::ZeroVector;
  if(Socket)ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
  Socket=nullptr;
 }
 // Every live frame, after the camera sample. Playing: this generation is shown.
 // Calls(scene caption): speech outside scenes, for the same lane (AshenCalls.h).
 template<class FLog,class FCallText> void Tick(ACameraActor* Cam,APlayerController* PC,uint32 Map,uint32 Generation,bool Playing,FCallText Calls,FLog Log){
  if(!Socket||!Cam)return;
  uint8 Raw[2048];int32 N=0;
  while(Socket->Recv(Raw,sizeof(Raw),N)&&N>0){
   FState Next;
   if(Decode(Raw,N,Next)){State=MoveTemp(Next);Has=true;}
  }
  // A paused game sends nothing: keep the picture. The menu covers it anyway.
  const bool Live=Has&&Playing&&State.Generation==Generation&&State.Map==Map;
  const bool Scene=Live&&State.Flags!=0;
  if(Scene!=WasCinematic){
   WasCinematic=Scene;
   Log(FString::Printf(TEXT("SCENE %s q=%u flags=%u fov=%.1f fade=%.2f"),
    Scene?TEXT("begin"):TEXT("end"),State.Q,State.Flags,State.Fov,State.Fade.A));
  }
  const bool OnlySky=Scene&&(State.Flags&4);
  if(OnlySky!=LevelHidden){
   const int32 Count=HideLevel(Cam->GetWorld(),Cam->GetActorLocation(),OnlySky);
   Log(FString::Printf(TEXT("SCENE level hidden=%d meshes=%d"),OnlySky?1:0,Count));
  }
  if(Void.Tick(Cam->GetWorld(),Cam->GetActorTransform(),OnlySky))
   Log(FString::Printf(TEXT("SCENE void light=%d lamps off=%d"),OnlySky?1:0,Void.Darkened()));
  UCameraComponent* C=Cam->GetCameraComponent();
  if(DefaultFov<=0.f)DefaultFov=C->FieldOfView;
  const float Fov=Scene&&State.Fov>0.f?State.Fov:DefaultFov;
  if(Zoomed||Scene){C->SetFieldOfView(Fov);Zoomed=Scene;}
  // A cut must not smear the previous shot over the new one.
  const FVector Eye=Cam->GetActorLocation();
  if(Live&&HasLastEye&&FVector::DistSquared(Eye,LastEye)>FMath::Square(300.f)&&PC&&PC->PlayerCameraManager)
   PC->PlayerCameraManager->SetGameCameraCutThisFrame();
  LastEye=Eye;HasLastEye=true;
  const float Alpha=Live?State.Fade.A:0.f;
  FadePanel->SetVisibility(Alpha>.002f?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(Alpha>.002f)FadePanel->SetBorderBackgroundColor(FLinearColor(State.Fade.R,State.Fade.G,State.Fade.B,Alpha));
  const FString Said=Live?State.Text:FString(),Other=Calls(Said);
  SetCaption(Said.IsEmpty()?Other:Said);
 }
 // The HUD, the crosshair and hints stay away from a scene.
 bool Active() const{return WasCinematic;}
 uint32 ActiveFlags() const{return WasCinematic?State.Flags:0u;}
};

} // namespace Ashen
