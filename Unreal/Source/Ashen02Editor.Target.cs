using UnrealBuildTool;
public class Ashen02EditorTarget : TargetRules {
 public Ashen02EditorTarget(TargetInfo Target) : base(Target) {
  Type=TargetType.Editor;
  DefaultBuildSettings=BuildSettingsVersion.Latest;
  IncludeOrderVersion=EngineIncludeOrderVersion.Latest;
  ExtraModuleNames.Add("Ashen02");
 }
}
