#pragma once

constexpr int AshenNpcSlotCount = 8;

struct AshenNpcIdentity {
  int Id = -1;
  int Serial = 0;
};

// Assigns up to AshenNpcSlotCount identities to slots, preserving the slots
// of identities (Id, Serial) that survive from the previous frame. New
// identities prefer slots that were already free (OldIds[I] == -1) over
// slots released by identities that disappeared in this frame. Fills
// NewIds/NewSerials (unused slots stay -1/0), Used and per-record Slots
// (-1 when no slot was available), and returns the placed count.
inline int AshenAssignNpcSlots(const int OldIds[AshenNpcSlotCount],
                               const int OldSerials[AshenNpcSlotCount],
                               const AshenNpcIdentity* Records,
                               int RecordCount, int NewIds[AshenNpcSlotCount],
                               int NewSerials[AshenNpcSlotCount],
                               bool Used[AshenNpcSlotCount],
                               int* RecordSlots) {
  for (int I = 0; I < AshenNpcSlotCount; I++) {
    NewIds[I] = -1;
    NewSerials[I] = 0;
    Used[I] = false;
  }
  for (int I = 0; I < RecordCount; I++) {
    RecordSlots[I] = -1;
  }
  // Reserve every identity that survives before placing any new identity.
  for (int R = 0; R < RecordCount; R++) {
    for (int I = 0; I < AshenNpcSlotCount; I++) {
      if (OldIds[I] == Records[R].Id && OldSerials[I] == Records[R].Serial) {
        Used[I] = true;
        NewIds[I] = Records[R].Id;
        NewSerials[I] = Records[R].Serial;
        break;
      }
    }
  }
  int NewCount = 0;
  for (int R = 0; R < RecordCount; R++) {
    int Slot = -1;
    for (int I = 0; I < AshenNpcSlotCount; I++) {
      if (Used[I] && NewIds[I] == Records[R].Id &&
          NewSerials[I] == Records[R].Serial) {
        Slot = I;
        break;
      }
    }
    if (Slot == -1) {
      for (int I = 0; I < AshenNpcSlotCount; I++) {
        if (!Used[I] && OldIds[I] == -1) {
          Slot = I;
          break;
        }
      }
      if (Slot == -1) {
        for (int I = 0; I < AshenNpcSlotCount; I++) {
          if (!Used[I]) {
            Slot = I;
            break;
          }
        }
      }
      if (Slot == -1) {
        continue;
      }
      Used[Slot] = true;
      NewIds[Slot] = Records[R].Id;
      NewSerials[Slot] = Records[R].Serial;
    }
    RecordSlots[R] = Slot;
    NewCount++;
  }
  return NewCount;
}
