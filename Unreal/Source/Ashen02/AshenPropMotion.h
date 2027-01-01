#pragma once
#include "../../../Bridge/prop_wire.h"

namespace AshenProp {
inline float throwSpeed(float kg){
 // fizyka-2 §4.3: reference delta-v only. The live impulse is already in vf43.
 float t=(kg-1.f)/99.f;
 return 2.54f*10.f*(1000.f+6000.f*(t<0?0.f:t>1?1.f:t))/kg;
}
}
