# Source after parsing RB_* and before starting UE. The renderer reads these at startup.
export RB_DRAMA=${RB_DRAMA:-1}; ashen_light_args=()
if [[ ${RB_RT:-0} == 1 ]]; then
  settings='[/Script/Engine.RendererSettings]'
  ashen_light_args+=("-ini:Engine:$settings:r.RayTracing=True,$settings:r.PathTracing=False,$settings:r.SkinCache.CompileShaders=True,$settings:r.Lumen.HardwareRayTracing=True,$settings:r.Lumen.HardwareRayTracing.LightingMode=2,$settings:r.MegaLights.EnableForProject=${RB_MEGA:-0}")

  # The fast CPU-skinned proxy has no GetDynamicRayTracingInstances.
  export RB_RIG_FAST_MESH=${RB_RIG_FAST_MESH:-0}
  if [[ ${RB_DRAMA:-0} != 1 ]]; then export RB_LOOK_AMBIENT=${RB_LOOK_AMBIENT:-.006}; fi
fi
if [[ ${RB_DRAMA:-0} == 1 ]]; then
  export RB_DAY_SOFT=${RB_DAY_SOFT:-.65}
  export RB_WINDOW_GLOW=${RB_WINDOW_GLOW:-3.3}
  export RB_LOOK_HIGHLIGHT=${RB_LOOK_HIGHLIGHT:-.53}
  export RB_NPC_LIGHT=${RB_NPC_LIGHT:-76}
  export RB_SUN=${RB_SUN:-18}
  export RB_LOOK_FOG=${RB_LOOK_FOG:-.39} RB_LOOK_GLOW=${RB_LOOK_GLOW:-1.2}
  export RB_LOOK_BLOOM=${RB_LOOK_BLOOM:-.68} RB_LOOK_SHADOW=${RB_LOOK_SHADOW:-.72}
fi
