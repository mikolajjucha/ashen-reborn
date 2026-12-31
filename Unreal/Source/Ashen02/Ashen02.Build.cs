using UnrealBuildTool;
public class Ashen02 : ModuleRules {
 public Ashen02(ReadOnlyTargetRules Target) : base(Target) {
  PCHUsage=PCHUsageMode.UseExplicitOrSharedPCHs;
  PublicDependencyModuleNames.AddRange(new[]{"Core","CoreUObject","Engine","Json","Sockets","Networking","Slate","SlateCore","RHI","RenderCore","InputCore","ProceduralMeshComponent","MeshDescription","StaticMeshDescription"});
 }
}
