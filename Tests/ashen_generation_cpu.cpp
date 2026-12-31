#include "../Unreal/Source/Ashen02/AshenGeneration.h"

#include <cstdio>

namespace {

int Failures = 0;

void Check(const char* Name, bool Actual, bool Expected) {
  if (Actual != Expected) {
    std::printf("FAIL %s: got %d, expected %d\n", Name, Actual ? 1 : 0,
                Expected ? 1 : 0);
    ++Failures;
  } else {
    std::printf("PASS %s\n", Name);
  }
}

}  // namespace

int main() {
  // Dozwolona nowsza generacja, ta sama mapa, bez oczekiwania.
  Check("same_map_newer", AshenGenerationAllowed(0u, 2u, 0u, 1u, false, 1u), true);
  // Mapa bieżąca poza zakresem 0..1.
  Check("map_too_large", AshenGenerationAllowed(2u, 2u, 2u, 1u, false, 1u), false);
  // Mapa docelowa poza zakresem 0..1.
  Check("next_map_too_large", AshenGenerationAllowed(0u, 2u, 2u, 1u, false, 1u), false);
  // Generacja zerowa.
  Check("gen_zero", AshenGenerationAllowed(0u, 0u, 0u, 0u, false, 0u), false);
  // Generacja starsza od wymaganej następnej.
  Check("gen_below_next", AshenGenerationAllowed(0u, 1u, 0u, 2u, false, 0u), false);
  // Próba cofnięcia w tej samej kolejce (ta sama mapa, Gen < NextGeneration).
  Check("rollback_same_queue", AshenGenerationAllowed(1u, 1u, 1u, 3u, false, 3u), false);
  // Zmiana mapy dokładnie przy Gen == NextGeneration jest odrzucana.
  Check("map_change_at_next_gen", AshenGenerationAllowed(0u, 2u, 1u, 2u, false, 1u), false);
  // Zmiana mapy przy Gen > NextGeneration jest dozwolona.
  Check("map_change_newer_gen", AshenGenerationAllowed(0u, 3u, 1u, 2u, false, 2u), true);
  // Waiting z tą samą generacją jest odrzucane.
  Check("waiting_same_generation", AshenGenerationAllowed(0u, 3u, 0u, 2u, true, 3u), false);
  // Nowsza generacja podczas Waiting jest dozwolona.
  Check("waiting_newer_generation", AshenGenerationAllowed(0u, 4u, 0u, 2u, true, 3u), true);
  // Bez Waiting równość Gen == Generation nie blokuje.
  Check("not_waiting_same_generation", AshenGenerationAllowed(0u, 2u, 0u, 1u, false, 2u), true);
  // Druga mapa (1) jako bieżąca i docelowa jest dozwolona.
  Check("map_one_allowed", AshenGenerationAllowed(1u, 2u, 1u, 1u, false, 1u), true);

  if (Failures != 0) {
    std::printf("%d case(s) failed\n", Failures);
    return 1;
  }
  std::printf("All cases passed\n");
  return 0;
}
