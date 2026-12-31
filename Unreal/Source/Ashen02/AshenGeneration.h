#pragma once

constexpr bool AshenGenerationAllowed(unsigned Map, unsigned Gen, unsigned NextMap,
                                      unsigned NextGeneration, bool Waiting,
                                      unsigned Generation) {
  if (Map > 1u || NextMap > 1u) {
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
