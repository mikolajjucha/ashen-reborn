#pragma once

// Maps of the AR04 protocol: the rows of Bridge/maps.h.
#define ASHEN_MAP(...) +1u
constexpr unsigned AshenMapCount = 0u
#include "../../../Bridge/maps.h"
    ;
#undef ASHEN_MAP
static_assert(AshenMapCount <= 64u, "FDebris keeps one bit per map");

constexpr bool AshenGenerationAllowed(unsigned Map, unsigned Gen, unsigned NextMap,
                                      unsigned NextGeneration, bool Waiting,
                                      unsigned Generation) {
  if (Map >= AshenMapCount || NextMap >= AshenMapCount) {
    return false;
  }
  if (Gen == 0u) {
    return false;
  }
  if (Gen < NextGeneration) {
    return false;
  }
  if (Map != NextMap && Gen == NextGeneration) {
    return false;
  }
  if (Waiting && Gen == Generation) {
    return false;
  }
  return true;
}
