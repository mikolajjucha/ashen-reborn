#include "../Unreal/Source/Ashen02/AshenNpcSlots.h"

#include <cstdio>

namespace {

int Failures = 0;

void Check(const char* Name, int Actual, int Expected) {
  if (Actual != Expected) {
    std::printf("FAIL %s: got %d, expected %d\n", Name, Actual, Expected);
    ++Failures;
  } else {
    std::printf("PASS %s\n", Name);
  }
}

struct Frame {
  int NewIds[AshenNpcSlotCount];
  int NewSerials[AshenNpcSlotCount];
  bool Used[AshenNpcSlotCount];
  int Slots[AshenNpcSlotCount];
  int Count = 0;
};

Frame Apply(const int OldIds[AshenNpcSlotCount],
            const int OldSerials[AshenNpcSlotCount],
            const AshenNpcIdentity* Records, int RecordCount) {
  Frame F;
  F.Count = AshenAssignNpcSlots(OldIds, OldSerials, Records, RecordCount,
                                F.NewIds, F.NewSerials, F.Used, F.Slots);
  return F;
}

void Commit(int Ids[AshenNpcSlotCount], int Serials[AshenNpcSlotCount],
            const Frame& F) {
  for (int I = 0; I < AshenNpcSlotCount; I++) {
    Ids[I] = F.NewIds[I];
    Serials[I] = F.NewSerials[I];
  }
}

}  // namespace

int main() {
  // Przetasowanie: te same tożsamości zachowują dotychczasowe sloty.
  {
    int Ids[8] = {10, 11, 12, -1, -1, -1, -1, -1};
    int Serials[8] = {1, 1, 1, 0, 0, 0, 0, 0};
    const AshenNpcIdentity Records[3] = {{12, 1}, {10, 1}, {11, 1}};
    const Frame F = Apply(Ids, Serials, Records, 3);
    Check("shuffle_count", F.Count, 3);
    Check("shuffle_slot_id12", F.Slots[0], 2);
    Check("shuffle_slot_id10", F.Slots[1], 0);
    Check("shuffle_slot_id11", F.Slots[2], 1);
    Check("shuffle_new_id_slot0", F.NewIds[0], 10);
    Check("shuffle_new_id_slot2", F.NewIds[2], 12);
  }
  // Zniknięcie: slot znikniętej tożsamości jest zwalniany, reszta bez zmian.
  {
    int Ids[8] = {10, 11, 12, -1, -1, -1, -1, -1};
    int Serials[8] = {1, 1, 1, 0, 0, 0, 0, 0};
    const AshenNpcIdentity Records[2] = {{10, 1}, {12, 1}};
    const Frame F = Apply(Ids, Serials, Records, 2);
    Check("disappear_count", F.Count, 2);
    Check("disappear_slot_id10", F.Slots[0], 0);
    Check("disappear_slot_id12", F.Slots[1], 2);
    Check("disappear_used_slot1", F.Used[1] ? 1 : 0, 0);
    Check("disappear_new_id_slot1", F.NewIds[1], -1);
    Check("disappear_new_serial_slot1", F.NewSerials[1], 0);
  }
  // Ponowne użycie ID z innym serialem: to nowa tożsamość, nie ocalała,
  // więc najpierw zajmuje dotychczas wolny slot, a nie własny zwolniony.
  {
    int Ids[8] = {10, -1, -1, -1, -1, -1, -1, -1};
    int Serials[8] = {1, 0, 0, 0, 0, 0, 0, 0};
    const AshenNpcIdentity Records[1] = {{10, 2}};
    Frame F = Apply(Ids, Serials, Records, 1);
    Check("reserial_count", F.Count, 1);
    Check("reserial_slot", F.Slots[0], 1);
    Check("reserial_old_slot_freed", F.NewIds[0], -1);
    Check("reserial_new_id", F.NewIds[1], 10);
    Check("reserial_new_serial", F.NewSerials[1], 2);
    // Po zatwierdzeniu klatki nowy serial trzyma swój slot przy przetasowaniu.
    Commit(Ids, Serials, F);
    const AshenNpcIdentity Again[1] = {{10, 2}};
    F = Apply(Ids, Serials, Again, 1);
    Check("reserial_stable_slot", F.Slots[0], 1);
  }
  // Pełna wymiana: 8 nowych tożsamości zajmuje sloty 0..7 w kolejności.
  {
    int Ids[8] = {10, 11, 12, 13, 14, 15, 16, 17};
    int Serials[8] = {1, 1, 1, 1, 1, 1, 1, 1};
    AshenNpcIdentity Records[8];
    for (int I = 0; I < 8; I++) Records[I] = {20 + I, 1};
    const Frame F = Apply(Ids, Serials, Records, 8);
    Check("full_swap_count", F.Count, 8);
    for (int I = 0; I < 8; I++) {
      char Name[64];
      std::snprintf(Name, sizeof(Name), "full_swap_slot_%d", I);
      Check(Name, F.Slots[I], I);
      std::snprintf(Name, sizeof(Name), "full_swap_new_id_%d", I);
      Check(Name, F.NewIds[I], 20 + I);
    }
  }
  // Pusta klatka: brak rekordów zwalnia wszystkie sloty.
  {
    int Ids[8] = {10, 11, -1, -1, -1, -1, -1, -1};
    int Serials[8] = {1, 1, 0, 0, 0, 0, 0, 0};
    const Frame F = Apply(Ids, Serials, nullptr, 0);
    Check("empty_count", F.Count, 0);
    int UsedCount = 0;
    int FreedCount = 0;
    for (int I = 0; I < 8; I++) {
      if (F.Used[I]) UsedCount++;
      if (F.NewIds[I] == -1 && F.NewSerials[I] == 0) FreedCount++;
    }
    Check("empty_used", UsedCount, 0);
    Check("empty_freed", FreedCount, 8);
  }
  // Preferencja: dotychczas wolny slot (stare Id == -1) wygrywa ze slotem
  // zwolnionym w tej klatce, nawet gdy zwolniony ma niższy indeks; dopiero
  // kolejna nowa tożsamość bierze zwolniony slot.
  {
    int Ids[8] = {10, 11, -1, 13, 14, 15, 16, 17};
    int Serials[8] = {1, 1, 0, 1, 1, 1, 1, 1};
    const AshenNpcIdentity Records[8] = {{10, 1}, {14, 1}, {15, 1}, {16, 1},
                                         {17, 1}, {99, 1}, {98, 1}, {97, 1}};
    const Frame F = Apply(Ids, Serials, Records, 8);
    Check("prefer_free_count", F.Count, 8);
    Check("prefer_free_survivor_slot", F.Slots[0], 0);
    Check("prefer_free_first_new_slot", F.Slots[5], 2);
    Check("prefer_free_second_new_slot", F.Slots[6], 1);
    Check("prefer_free_third_new_slot", F.Slots[7], 3);
    Check("prefer_free_new_id_slot2", F.NewIds[2], 99);
    Check("prefer_free_new_id_slot1", F.NewIds[1], 98);
    Check("prefer_free_new_id_slot3", F.NewIds[3], 97);
  }

  if (Failures != 0) {
    std::printf("%d case(s) failed\n", Failures);
    return 1;
  }
  std::printf("All cases passed\n");
  return 0;
}
