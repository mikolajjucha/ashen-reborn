using UnrealBuildTool;
public class Ashen02Target : TargetRules {
 public Ashen02Target(TargetInfo Target) : base(Target) {
  Type=TargetType.Game;
  DefaultBuildSettings=BuildSettingsVersion.Latest;
  IncludeOrderVersion=EngineIncludeOrderVersion.Latest;
  ExtraModuleNames.Add("Ashen02");
 }
}
