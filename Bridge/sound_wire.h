#pragma once
// SD01, little endian, float32, Source coordinates. Shared by clang-cl and UE.
namespace AshenSound {
constexpr unsigned Magic=0x31304453,Port=28032;
enum : unsigned { Start=1, Change=2, Stop=3, Listener=4 };
enum : unsigned {
 Static=1, Server=2, Follow=4, Stream=8, LoopKnown=16, Loop=32,
 Dry=64, LegacyLevel=128, Unmatched=256, HasMix=512
};
enum : unsigned { Volume=1, Pitch=2, Stopped=4, Moved=8, MixChanged=16 };
struct Point {float X,Y,Z;};
struct Packet {
 unsigned Tag,Run,Seq,Ms,Frame,ServerQ,Kind,Guid;
 float Time;
 int Entity,Channel,Level,BasePitch,Room,Dsp,Speaker;
 unsigned Flags,Attributes,Delta,ReadErrors,SendErrors;
 float Gain,Delay,DspMix,Radius;
 Point Pos,Direction,Right,Up;
 char Path[260]; // resolved name, including the original control prefix
};
static_assert(sizeof(Packet)==408);
inline bool Prefix(char C){
 switch(C){
 case '*':case '?':case '!':case '#':case '@':case '>':case '<':
 case '^':case ')':case '}':case '~':case '$':return true;
 default:return false;
 }
}
}
