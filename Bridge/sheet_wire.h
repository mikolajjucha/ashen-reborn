#pragma once
// Little endian, UDP 127.0.0.1. No platform, engine or CRT includes.
namespace AshenSheet {
constexpr unsigned StatePort=28038, CommandPort=28039;
constexpr int FirstSkill=60, SkillCount=31, ItemCount=50, CellCount=48, FirstBelt=39;
enum : unsigned { Ready=1, Paused=2, Frozen=4 };
enum : unsigned { CanBuy=1, NeedsSkill=2, NeedsPoints=4, AtMax=8, Exists=16 };
enum : unsigned { CanUse=1, Equipped=2, CannotUse=4 };
enum : unsigned { Buy=1, Use=2, Move=3, Drop=4 };
enum : int { Sent=1, BadSession=-1, NoPlayer=-2, IsPaused=-3, IsFrozen=-4,
 BadArgument=-5, MissingItem=-6, Requirement=-7, TooExpensive=-8, MaxLevel=-9,
 Unavailable=-10, Refused=-11, Stale=-12, IsDead=-13 };
// UI01 compacts the bag and skips holes. The original 0..49 item index
// is carried as index+1 in bits 8..15 of UiItem.flags. -1 = unknown.
constexpr int itemIndex(unsigned flags){return int((flags>>8)&255)-1;}
#pragma pack(push,1)
struct Skill { unsigned char level,max,cost,state; }; // cost 255 = unavailable
struct State {
 char magic[4]; // SH01
 unsigned seq,ms,session;
 int points;
 unsigned flags;
 Skill skill[SkillCount]; // field - FirstSkill
 int equipped[8]; // weapon, shield, armor, ring, ring2, helmet, reserved x2. Absent = -1
 unsigned char usable[ItemCount]; // by itemIndex(), not cell or UI01 row
 unsigned doneSeq;
 int doneResult; // Sent = dispatched to game, actual result comes in later snapshots
};
struct Command {
 char magic[4]; // SC01
 unsigned seq,session,kind,arg,arg2;
 // seq nonzero increasing per session. Retry identical bytes. One pending at a time.
 // Buy: field 60..90. Use/Drop: itemIndex 0..49, optional arg2=UI01 id (0 if unknown).
 // Move: arg=source cell, arg2=target cell, both 0..47 (belt 39..47).
};
#pragma pack(pop)
static_assert(sizeof(Skill)==4 && sizeof(State)==238 && sizeof(Command)==24);
}
