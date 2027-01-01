// Map entity I/O of Source, computed without the engine: entities, connections,
// the event queue and the logic classes. Pure C++, shared by UE and the CPU test.
// Data: Private/Logic/<map>.lg (Tools/logic_export.py). Step 1 of stage 5: this
// world only runs beside Source (AshenLogicShadow.h), it changes nothing in game.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace AshenLogic
{
constexpr double TickSeconds=.015;
// Thinks (logic_timer, a mover's arrival) come one tick after their rounded time;
// measured on fissure_timer: refire .1 prints every 8 ticks, not every 7.
inline double ThinkDelay(double Seconds){return (std::ceil(std::max(0.0,Seconds)/TickSeconds-1e-6)+1)*TickSeconds;}

inline std::string Lower(std::string S){for(char&C:S)if(C>='A'&&C<='Z')C+=32;return S;}
inline bool Same(const std::string&A,const std::string&B){return Lower(A)==Lower(B);}
inline bool Number(const std::string&S,double&V)
{
    if(S.empty())return false;
    char*End=nullptr;V=std::strtod(S.c_str(),&End);
    return End&&!*End&&std::isfinite(V);
}
inline std::string Text(double V){char B[32];std::snprintf(B,sizeof(B),"%g",V);return B;}
inline std::vector<std::string> Split(const std::string&S,char C)
{
    std::vector<std::string>R;size_t From=0;
    for(;;){const size_t At=S.find(C,From);R.push_back(S.substr(From,At==std::string::npos?At:At-From));
        if(At==std::string::npos)return R;
        From=At+1;}
}
// Source name match: case blind, a trailing * matches any rest.
inline bool NameMatch(const std::string&Pattern,const std::string&Name)
{
    if(Name.empty())return false;
    const std::string P=Lower(Pattern),N=Lower(Name);
    if(!P.empty()&&P.back()=='*')return N.compare(0,P.size()-1,P,0,P.size()-1)==0;
    return P==N;
}

struct Connection
{
    std::string Output,Target,Input,Param;
    float Delay=0;int Times=-1;bool On=true;
};

enum class Mover{Closed,Opening,Open,Closing};

struct Entity
{
    std::string Class,Name;
    std::map<std::string,std::string>Keys;   // lower case keys
    std::vector<Connection>Out;
    float Mins[3]={0,0,0},Maxs[3]={0,0,0};bool Bounds=false;

    bool Alive=true,Dormant=false,Disabled=false,Locked=false;
    bool Bool=false;                         // branch value, relay refire wait
    double Value=0,Min=0,Max=0;bool HitMin=false,HitMax=false;
    std::string Cases[16];
    std::vector<int>Listeners,Branches;int ListenerState=0;
    Mover Move=Mover::Closed;double MoveFrom=0,MoveTarget=0,MoveStart=0,Position=0,Speed=0;
    uint64_t MoveSerial=0;

    const std::string&Key(const char*K)const
    {
        static const std::string Empty;const auto It=Keys.find(K);return It==Keys.end()?Empty:It->second;
    }
    double Num(const char*K,double Default=0)const{double V;return Number(Key(K),V)?V:Default;}
    int Flags()const{return int(Num("spawnflags"));}
    const std::string&DebugName()const{return Name.empty()?Class:Name;}
    bool Present()const{return Alive&&!Dormant;}
    bool Door()const{return Class=="func_door"||Class=="func_door_rotating"||Class=="func_movelinear";}
    // func_door "starts open" (flag 1) swaps its two places: it rests in the
    // logical closed state, and leaving it prints OnClose (seen in Source logs,
    // Room04.door.02); arrival there is still OnFullyOpen.
    bool Inverted()const{return Class=="func_door"&&(int(Num("spawnflags"))&1)!=0;}
};

// Reads the text written by Tools/logic_export.py.
inline bool ParseMap(const std::string&Data,std::vector<Entity>&Out)
{
    Out.clear();size_t From=0;
    while(From<Data.size())
    {
        size_t To=Data.find('\n',From);if(To==std::string::npos)To=Data.size();
        const std::vector<std::string>F=Split(Data.substr(From,To-From),'\t');From=To+1;
        if(F[0]=="E"&&F.size()>=3){Out.emplace_back();Out.back().Class=F[2];}
        else if(Out.empty())continue;
        else if(F[0]=="K"&&F.size()>=3)
        {
            const std::string K=Lower(F[1]);
            if(K=="targetname")Out.back().Name=F[2];
            Out.back().Keys[K]=F[2];
        }
        else if(F[0]=="B"&&F.size()>=7)
        {
            Entity&E=Out.back();E.Bounds=true;
            for(int I=0;I<3;++I){E.Mins[I]=float(std::atof(F[1+I].c_str()));E.Maxs[I]=float(std::atof(F[4+I].c_str()));}
        }
        else if(F[0]=="O"&&F.size()>=8)
        {
            Connection C;C.Output=F[1];C.Target=F[2];C.Input=F[3];C.Param=F[4];
            C.Delay=float(std::atof(F[5].c_str()));C.Times=std::atoi(F[6].c_str());C.On=std::atoi(F[7].c_str())!=0;
            Out.back().Out.push_back(C);
        }
    }
    return !Out.empty();
}

// Who queued an event: the computed world itself, or a fact taken from Source.
enum class Origin{Computed,Given};

struct Event
{
    double Time=0;uint64_t Seq=0;
    std::string Target;int Direct=-1;        // Direct: one entity (internal events)
    std::string Input,Param,CallerName;
    int Activator=-1,Caller=-1;bool HasCaller=false;
    Origin From=Origin::Computed;
    uint64_t Serial=0;                       // mover arrival, cancelled by a new move
};

enum class MapLoad{NewGame,Transition,Load};

class World
{
public:
    static constexpr int Player=-2,Nobody=-1;
    std::vector<Entity>Entities;
    double Now=0;

    // Observers. Fire: one connection was queued. Input: one entity took an input.
    std::function<void(const Entity&,const Connection&,Origin)>OnFire;
    std::function<void(const Event&,const Entity&)>OnInput;
    std::function<void(const Event&)>OnUnhandled;

    void Load(std::vector<Entity>In)
    {
        Entities=std::move(In);Queue.clear();Seq=0;Now=0;Templates.clear();Spawned=0;
        const size_t Count=Entities.size();
        for(size_t I=0;I<Count;++I)Init(int(I));
        // Template members leave the map at spawn and come back with ForceSpawn.
        for(size_t I=0;I<Count;++I)
        {
            if(Entities[I].Class!="point_template")continue;
            std::vector<int>Members;
            for(int N=1;N<=16;++N)
            {
                char Key[16];std::snprintf(Key,sizeof(Key),"template%02d",N);
                const std::string Want=Entities[I].Key(Key);
                if(Want.empty())continue;
                for(size_t J=0;J<Count;++J)
                    if(J!=I&&NameMatch(Want,Entities[J].Name)){Members.push_back(int(J));Entities[J].Dormant=true;}
            }
            Templates[int(I)]=Members;
        }
        for(size_t I=0;I<Entities.size();++I)if(Entities[I].Present())Activate(int(I));
    }

    // logic_auto thinks shortly after the spawn; the shadow calls this when it does.
    void FireAuto(MapLoad Kind)
    {
        const size_t Count=Entities.size();
        for(size_t I=0;I<Count;++I)
        {
            Entity&E=Entities[I];
            if(!E.Present()||E.Class!="logic_auto")continue;
            const char*First=Kind==MapLoad::NewGame?"OnNewGame":Kind==MapLoad::Transition?"OnMapTransition":"OnLoadGame";
            Fire(int(I),First,Nobody);
            if(Kind!=MapLoad::Load)Fire(int(I),"OnMapSpawn",Nobody);
            if(E.Flags()&1)Entities[I].Alive=false;
        }
        for(size_t I=0;I<Count;++I)
            if(Entities[I].Present()&&Entities[I].Class=="logic_relay")Fire(int(I),"OnSpawn",Nobody);
    }

    void Fire(int Source,const char*Output,int Activator,const std::string&Value=std::string(),Origin From=Origin::Computed)
    {
        const std::string Want=Lower(Output);
        // Source prepends each connection as it reads the map: last one fires first.
        for(size_t I=Entities[Source].Out.size();I-->0;)
            if(Lower(Entities[Source].Out[I].Output)==Want)FireOne(Source,int(I),Activator,Value,From);
    }

    // Queue one connection of an entity and consume one of its times.
    void FireOne(int Source,int Index,int Activator,const std::string&Value,Origin From)
    {
        Entity&E=Entities[Source];Connection&C=E.Out[Index];
        if(!C.On||!C.Times)return;
        Event V;V.Time=Now+C.Delay;V.Target=C.Target;V.Input=C.Input;V.Param=C.Param.empty()?Value:C.Param;
        V.Activator=Activator;V.Caller=Source;V.HasCaller=true;V.CallerName=E.Name;V.From=From;
        if(OnFire)OnFire(E,C,From);
        if(C.Times>0)--C.Times;
        Push(V);
    }

    void Push(Event V){V.Seq=++Seq;Queue.emplace(std::make_pair(V.Time,V.Seq),std::move(V));}

    // CEventQueue::ServiceEvents: earliest first, equal times in order of adding.
    void Service()
    {
        int Budget=20000;
        while(!Queue.empty()&&Queue.begin()->first.first<=Now+1e-6&&--Budget>0)
        {
            const Event V=Queue.begin()->second;Queue.erase(Queue.begin());Execute(V);
        }
    }

    void Cancel(int Caller)
    {
        for(auto It=Queue.begin();It!=Queue.end();)
            if(It->second.HasCaller&&It->second.Caller==Caller)It=Queue.erase(It);else ++It;
    }

    size_t Pending()const{return Queue.size();}

    // Is the door already moving that way, or is the input that will do it due?
    bool Expects(int Door,bool Open)const
    {
        const Entity&E=Entities[Door];
        if(Open?E.Move==Mover::Open||E.Move==Mover::Opening:E.Move==Mover::Closed||E.Move==Mover::Closing)return true;
        for(const auto&Q:Queue)
        {
            if(Q.first.first>Now+8*TickSeconds)break;
            const std::string In=Lower(Q.second.Input);
            if((In=="toggle"||(Open?In.compare(0,4,"open")==0:In.compare(0,5,"close")==0))&&
               NameMatch(Q.second.Target,E.DebugName()))return true;
        }
        return false;
    }

    // A move Source started on its own (a player's use, a touch).
    void Move(int Door,bool Open)
    {
        Travel(Door,Open?1:0);Fire(Door,Open!=Entities[Door].Inverted()?"OnOpen":"OnClose",Player,std::string(),Origin::Given);
    }

    // A trigger_once and a fired logic_relay with "only once" leave the map.
    void Remove(int I){if(I<0||!Entities[I].Alive)return;Entities[I].Alive=false;NotifyListeners(I);}

    std::vector<int>Find(const std::string&Name,int Activator=Nobody,int Caller=Nobody)const
    {
        std::vector<int>R;
        if(Name.empty())return R;
        if(Name[0]=='!')
        {
            const std::string N=Lower(Name);
            const int I=N=="!activator"?Activator:(N=="!caller"||N=="!self")?Caller:N=="!player"?Player:Nobody;
            if(I==Player){const int P=PlayerEntity();if(P>=0)R.push_back(P);}
            else if(I>=0&&Entities[I].Present())R.push_back(I);
            return R;
        }
        for(size_t I=0;I<Entities.size();++I)
            if(Entities[I].Present()&&NameMatch(Name,Entities[I].Name))R.push_back(int(I));
        if(R.empty())
            for(size_t I=0;I<Entities.size();++I)
                if(Entities[I].Present()&&NameMatch(Name,Entities[I].Class))R.push_back(int(I));
        if(R.empty()&&Same(Name,"player")){const int P=PlayerEntity();if(P>=0)R.push_back(P);}
        return R;
    }

    int PlayerEntity()const
    {
        for(size_t I=0;I<Entities.size();++I)if(Entities[I].Class=="player")return int(I);
        return Nobody;
    }

    // Seconds a door needs for its full way (0: unknown).
    static double TravelTime(const Entity&E)
    {
        double Speed=E.Speed>0?E.Speed:100,Distance=0;
        if(E.Class=="func_door_rotating")Distance=std::fabs(E.Num("distance"));
        else if(E.Class=="func_movelinear")Distance=std::fabs(E.Num("movedistance"));
        else if(E.Bounds)
        {
            double Pitch=0,Yaw=0;
            const std::vector<std::string>A=Split(E.Key("movedir"),' ');
            if(A.size()>1){Pitch=std::atof(A[0].c_str())*.017453292519943295;Yaw=std::atof(A[1].c_str())*.017453292519943295;}
            const double Dir[3]={std::cos(Pitch)*std::cos(Yaw),std::cos(Pitch)*std::sin(Yaw),-std::sin(Pitch)};
            // The engine widens a brush model by 1 on each side and the door takes
            // 2 off again: the way is the size as stored in the map.
            for(int I=0;I<3;++I)Distance+=std::fabs(Dir[I])*(E.Maxs[I]-E.Mins[I]);
            Distance-=E.Num("lip");
        }
        return Distance>0?Distance/Speed:0;
    }

    // Where the mover is now, 0 closed to 1 open (linear, as LinearMove does).
    double MoverPosition(const Entity&E)const
    {
        if(E.Move==Mover::Closed||E.Move==Mover::Open)return E.Position;
        const double Full=TravelTime(E);
        if(Full<=0)return E.MoveTarget;
        const double Step=(Now-E.MoveStart)/Full;
        return E.MoveTarget>E.MoveFrom?std::min(E.MoveTarget,E.MoveFrom+Step):std::max(E.MoveTarget,E.MoveFrom-Step);
    }

private:
    std::map<std::pair<double,uint64_t>,Event>Queue;
    uint64_t Seq=0;
    std::map<int,std::vector<int>>Templates;
    int Spawned=0;

    void Init(int I)
    {
        Entity&E=Entities[I];const std::string&C=E.Class;
        E.Disabled=E.Num("startdisabled")!=0;
        if(C=="logic_branch")E.Bool=E.Num("initialvalue")!=0;
        else if(C=="math_counter"){E.Value=E.Num("startvalue");E.Min=E.Num("min");E.Max=E.Num("max");}
        else if(C=="logic_compare")E.Value=E.Num("initialvalue");
        else if(C=="logic_case")
            for(int N=1;N<=16;++N){char K[16];std::snprintf(K,sizeof(K),"case%02d",N);E.Cases[N-1]=E.Key(K);}
        else if(E.Door())
        {
            E.Speed=E.Num("speed",100);if(E.Speed<=0)E.Speed=100;
            E.Locked=C!="func_movelinear"&&(E.Flags()&2048)!=0;
            if(C=="func_movelinear")E.Position=std::min(1.0,std::max(0.0,E.Num("startposition")));
            else E.Position=E.Num("spawnpos")!=0?1:0;
            E.Move=E.Position>=1?Mover::Open:Mover::Closed;
        }
    }

    void Activate(int I)
    {
        Entity&E=Entities[I];
        if(E.Class=="logic_branch_listener")
        {
            E.Branches.clear();
            for(int N=1;N<=16;++N)
            {
                char K[16];std::snprintf(K,sizeof(K),"branch%02d",N);
                const std::string Want=E.Key(K);
                if(Want.empty())continue;
                for(size_t J=0;J<Entities.size();++J)
                    if(Entities[J].Class=="logic_branch"&&Entities[J].Present()&&NameMatch(Want,Entities[J].Name))
                    {
                        E.Branches.push_back(int(J));
                        // One notification per listener, however often it names a branch.
                        std::vector<int>&L=Entities[J].Listeners;
                        if(std::find(L.begin(),L.end(),I)==L.end())L.push_back(I);
                    }
            }
        }
        else if(E.Class=="logic_timer"&&!E.Disabled)Timer(I);
    }

    void Internal(int Target,const char*Input,int Activator,int Caller,double Delay,uint64_t Serial=0)
    {
        Event V;V.Time=Now+Delay;V.Direct=Target;V.Input=Input;V.Activator=Activator;V.Caller=Caller;
        V.HasCaller=Caller>=0;if(Caller>=0)V.CallerName=Entities[Caller].Name;
        V.Serial=Serial;Push(V);
    }

    void Timer(int I)
    {
        Entity&E=Entities[I];
        // A random interval cannot be known; Source's OnTimer is then given.
        if(E.Num("userandomtime")!=0)return;
        Internal(I,"_Timer",I,I,ThinkDelay(E.Num("refiretime")),++E.MoveSerial);
    }

    void NotifyListeners(int Branch)
    {
        if(Entities[Branch].Class!="logic_branch")return;
        const std::vector<int>L=Entities[Branch].Listeners;
        for(int I:L)
            if(Entities[I].Present())Internal(I,"_OnLogicBranchChanged",Branch,Branch,0);
    }

    void Execute(const Event&V)
    {
        if(V.Direct>=0)
        {
            if(!Entities[V.Direct].Present())return;
            // Timer and arrival are thinks, not inputs: Source does not print them.
            if(V.Input=="_Timer"){TimerDue(V);return;}
            if(V.Input=="_Arrive"){Arrive(V);return;}
            if(V.Input=="_Return")
            {
                const int I=V.Direct;
                if(V.Serial==Entities[I].MoveSerial&&Entities[I].Move==Mover::Open)
                {
                    Travel(I,0);Fire(I,Entities[I].Inverted()?"OnOpen":"OnClose",I);
                }
                return;
            }
            if(OnInput)OnInput(V,Entities[V.Direct]);
            Accept(V.Direct,V);return;
        }
        const std::vector<int>Found=Find(V.Target,V.Activator,V.Caller);
        if(Found.empty()){if(OnUnhandled)OnUnhandled(V);return;}
        for(int I:Found)
        {
            if(!Entities[I].Present())continue;
            if(OnInput)OnInput(V,Entities[I]);
            Accept(I,V);
        }
    }

    void Accept(int I,const Event&V)
    {
        const std::string In=Lower(V.Input);const std::string C=Entities[I].Class;const int A=V.Activator;
        double N=0;const bool IsNumber=Number(V.Param,N);
        if(In=="kill"){Remove(I);return;}
        if(In=="killhierarchy")
        {
            const std::string Parent=Entities[I].Name;Remove(I);
            if(!Parent.empty())
                for(size_t J=0;J<Entities.size();++J)
                    if(Same(Entities[J].Key("parentname"),Parent))Remove(int(J));
            return;
        }
        if(In.size()==9&&In.compare(0,8,"fireuser")==0)
        {
            const char Out[]={'O','n','U','s','e','r',In[8],0};Fire(I,Out,A);return;
        }
        if(In=="addoutput"){AddOutput(I,V.Param);return;}
        // Breaking or a single explosion removes the entity (after the input).
        if((In=="break"&&(C.compare(0,5,"prop_")==0||C=="func_breakable"||C=="func_physbox"))||
           (In=="explode"&&C=="env_explosion"&&!(Entities[I].Flags()&2))){Remove(I);return;}
        // CLogicBranch and friends use Enable/Disable only where listed here.
        if(In=="disable")Entities[I].Disabled=true;
        else if(In=="enable")Entities[I].Disabled=false;

        if(C=="logic_relay")Relay(I,In,A);
        else if(C=="logic_branch")Branch(I,In,A,IsNumber&&N!=0);
        else if(C=="logic_branch_listener"){if(In=="_onlogicbranchchanged"||In=="test")Listen(I,A);}
        else if(C=="logic_case")
        {
            // Bool: the next output is a random pick only Source knows.
            if(In.compare(0,10,"pickrandom")==0)Entities[I].Bool=true;
            else if(In=="invalue")Entities[I].Bool=false;
            Case(I,In,A,V.Param);
        }
        else if(C=="logic_compare")Compare(I,In,A,IsNumber,N);
        else if(C=="math_counter")Counter(I,In,A,IsNumber,N);
        else if(C=="logic_timer")
        {
            if(In=="enable")Timer(I);
            else if(In=="disable")++Entities[I].MoveSerial;
            else if(In=="toggle")
            {
                Entities[I].Disabled=!Entities[I].Disabled;
                if(Entities[I].Disabled)++Entities[I].MoveSerial;else Timer(I);
            }
            else if(In=="firetimer"&&!Entities[I].Disabled)Fire(I,"OnTimer",I);
            else if(In=="refiretime"&&IsNumber){Entities[I].Keys["refiretime"]=V.Param;if(!Entities[I].Disabled)Timer(I);}
            else if(In=="resettimer"&&!Entities[I].Disabled)Timer(I);
        }
        else if(C=="point_template"){if(In=="forcespawn")Spawn(I,A);}
        else if(C=="env_fade"){if(In=="fade")Fire(I,"OnBeginFade",A);}
        else if(C=="trigger_changelevel"){if(In=="changelevel")Fire(I,"OnChangeLevel",I);}
        else if(Entities[I].Door())DoorInput(I,In,A,IsNumber,N);
    }

    void Relay(int I,const std::string&In,int A)
    {
        Entity&E=Entities[I];
        if(In=="trigger")
        {
            if(E.Disabled||E.Bool)return;
            Fire(I,"OnTrigger",A);
            // GetMaxDelay looks at what is left: spent connections are gone.
            float Longest=0;
            for(const Connection&C:Entities[I].Out)
                if(C.On&&C.Times&&Same(C.Output,"OnTrigger"))Longest=std::max(Longest,C.Delay);
            Entity&After=Entities[I];
            if(After.Flags()&1){Remove(I);return;}
            if(!(After.Flags()&2)){After.Bool=true;Internal(I,"EnableRefire",I,I,Longest+.001);}
        }
        else if(In=="enablerefire")E.Bool=false;
        else if(In=="cancelpending"){Cancel(I);Entities[I].Bool=false;}
        else if(In=="toggle")E.Disabled=!E.Disabled;
    }

    void Branch(int I,const std::string&In,int A,bool Value)
    {
        Entity&E=Entities[I];
        bool Test=false,New=E.Bool;
        if(In=="setvalue")New=Value;
        else if(In=="setvaluetest"){New=Value;Test=true;}
        else if(In=="toggle")New=!E.Bool;
        else if(In=="toggletest"){New=!E.Bool;Test=true;}
        else if(In=="test")Test=true;
        else return;
        if(New!=E.Bool){E.Bool=New;NotifyListeners(I);}
        if(Test)Fire(I,Entities[I].Bool?"OnTrue":"OnFalse",A);
    }

    void Listen(int I,int A)
    {
        Entity&E=Entities[I];
        bool True=false,False=false;
        for(int J:E.Branches)
        {
            if(Entities[J].Present()&&Entities[J].Bool)True=true;else False=true;
        }
        const int State=True&&!False?1:False&&!True?2:3;
        if(State==E.ListenerState)return;
        E.ListenerState=State;
        Fire(I,State==1?"OnAllTrue":State==2?"OnAllFalse":"OnMixed",A);
    }

    void Case(int I,const std::string&In,int A,const std::string&Param)
    {
        if(In!="invalue")return;             // PickRandom: Source decides, given
        Entity&E=Entities[I];
        double Want=0;const bool IsNumber=Number(Param,Want);
        bool Found=false;
        for(int N=0;N<16;++N)
        {
            if(E.Cases[N].empty())continue;
            double Have=0;
            if(Same(E.Cases[N],Param)||(IsNumber&&Number(E.Cases[N],Have)&&Have==Want))
            {
                char Out[16];std::snprintf(Out,sizeof(Out),"OnCase%02d",N+1);
                Fire(I,Out,A);Found=true;break;        // OnCaseNN carries no value
            }
        }
        if(!Found)Fire(I,"OnDefault",A,Param);
    }

    void Compare(int I,const std::string&In,int A,bool IsNumber,double N)
    {
        Entity&E=Entities[I];
        if(In=="setvalue"&&IsNumber){E.Value=N;return;}
        if(In=="setcomparevalue"&&IsNumber){E.Keys["comparevalue"]=Text(N);return;}
        if(In=="setvaluecompare"&&IsNumber)E.Value=N;else if(In!="compare")return;
        const double Value=E.Value,Other=E.Num("comparevalue");const std::string Param=Text(Value);
        if(Value==Other)Fire(I,"OnEqualTo",A,Param);
        else
        {
            Fire(I,"OnNotEqualTo",A,Param);
            Fire(I,Value>Other?"OnGreaterThan":"OnLessThan",A,Param);
        }
    }

    void Counter(int I,const std::string&In,int A,bool IsNumber,double N)
    {
        Entity&E=Entities[I];
        double New=E.Value;bool Quiet=false;
        if(In=="sethitmax"&&IsNumber){E.Max=N;if(E.Min>E.Max)E.Min=E.Max;}
        else if(In=="sethitmin"&&IsNumber){E.Min=N;if(E.Max<E.Min)E.Max=E.Min;}
        else if(In=="getvalue"){Fire(I,"OnGetValue",A,Text(E.Value));return;}
        else if(E.Disabled||!IsNumber)return;
        else if(In=="add")New+=N;
        else if(In=="subtract")New-=N;
        else if(In=="multiply")New*=N;
        else if(In=="divide"){if(N!=0)New/=N;}
        else if(In=="setvalue")New=N;
        else if(In=="setvaluenofire"){New=N;Quiet=true;}
        else return;
        if(E.Min!=0||E.Max!=0)
        {
            const bool AtMax=New>=E.Max,AtMin=New<=E.Min;
            const bool NewMax=AtMax&&!E.HitMax,NewMin=AtMin&&!E.HitMin;
            const double Clamped=std::min(E.Max,std::max(E.Min,New));
            if(!Quiet){E.HitMax=AtMax;E.HitMin=AtMin;}
            E.Value=Clamped;
            if(!Quiet&&NewMax)Fire(I,"OnHitMax",A);
            if(!Quiet&&NewMin)Fire(I,"OnHitMin",A);
        }
        else E.Value=New;
        if(!Quiet)Fire(I,"OutValue",A,Text(Entities[I].Value));
    }

    void AddOutput(int I,const std::string&Param)
    {
        // "OnTrigger target:input:param:delay:times"
        const size_t Space=Param.find(' ');if(Space==std::string::npos)return;
        const std::vector<std::string>F=Split(Param.substr(Space+1),':');
        if(F.size()<2)return;
        Connection C;C.Output=Param.substr(0,Space);C.Target=F[0];C.Input=F[1];
        if(F.size()>2)C.Param=F[2];
        if(F.size()>3)C.Delay=float(std::atof(F[3].c_str()));
        if(F.size()>4)C.Times=std::atoi(F[4].c_str());
        Entities[I].Out.push_back(C);
    }

    void Spawn(int Template,int A)
    {
        const auto It=Templates.find(Template);
        if(It==Templates.end())return;
        const std::vector<int>Members=It->second;
        const bool Preserve=(Entities[Template].Flags()&2)!=0;
        char Suffix[16]="";if(!Preserve)std::snprintf(Suffix,sizeof(Suffix),"&%04d",Spawned++);
        std::set<std::string>Names;
        for(int M:Members)Names.insert(Lower(Entities[M].Name));
        std::vector<int>New;
        for(int M:Members)
        {
            Entity E=Entities[M];                    // dormant original stays as the mould
            E.Dormant=false;E.Alive=true;E.Listeners.clear();E.Branches.clear();
            if(!Preserve)
            {
                if(!E.Name.empty())E.Name+=Suffix;
                for(Connection&C:E.Out)if(Names.count(Lower(C.Target)))C.Target+=Suffix;
            }
            Entities.push_back(std::move(E));
            New.push_back(int(Entities.size())-1);
        }
        for(int N:New){Init(N);Activate(N);}
        Fire(Template,"OnEntitySpawned",A);
    }

    // Start a move towards Target (0..1); OnFully* follows on arrival.
    void Travel(int I,double Target)
    {
        Entity&E=Entities[I];
        const double From=MoverPosition(E);
        E.MoveFrom=From;E.MoveTarget=Target;E.MoveStart=Now;E.Position=From;
        E.Move=Target>From?Mover::Opening:Mover::Closing;
        // At least one tick: a door without a way must not spin in one frame.
        Internal(I,"_Arrive",I,I,ThinkDelay(TravelTime(E)*std::fabs(Target-From)),++E.MoveSerial);
    }

    void Arrive(const Event&V)
    {
        Entity&E=Entities[V.Direct];
        if(V.Serial!=E.MoveSerial)return;
        E.Position=E.MoveTarget;
        const bool Opening=E.Move==Mover::Opening;
        E.Move=E.Position>=1?Mover::Open:Mover::Closed;
        const int I=V.Direct;
        if(E.Class=="func_movelinear")
        {
            if(E.Position>=1)Fire(I,"OnFullyOpen",I);
            else if(E.Position<=0)Fire(I,"OnFullyClosed",I);
            return;
        }
        Fire(I,Opening?"OnFullyOpen":"OnFullyClosed",I);
        // Doors that return by themselves: wait >= 0 and not "toggle" (32).
        const Entity&After=Entities[I];
        if(Opening&&!(After.Flags()&32)&&After.Num("wait")>=0&&After.MoveSerial==V.Serial)
            Internal(I,"_Return",I,I,After.Num("wait"),V.Serial);
    }

    void DoorInput(int I,const std::string&In,int A,bool IsNumber,double N)
    {
        Entity&E=Entities[I];
        if(E.Class=="func_movelinear")
        {
            if(In=="open")Travel(I,1);
            else if(In=="close")Travel(I,0);
            else if(In=="setposition"&&IsNumber)Travel(I,std::min(1.0,std::max(0.0,N)));
            else if(In=="setspeed"&&IsNumber&&N>0)E.Speed=N;
            return;
        }
        const bool Up=E.Move==Mover::Open||E.Move==Mover::Opening;
        if(In=="lock")E.Locked=true;
        else if(In=="unlock")E.Locked=false;
        else if(In=="setspeed"&&IsNumber&&N>0)E.Speed=N;
        else if(In=="open"||In=="opencrush"||(In=="toggle"&&!Up))
        {
            if(Up||E.Locked)return;
            Travel(I,1);Fire(I,Entities[I].Inverted()?"OnClose":"OnOpen",A);
        }
        else if(In=="close"||In=="closecrush"||(In=="toggle"&&Up))
        {
            if(E.Move==Mover::Closed||E.Move==Mover::Closing)return;
            Travel(I,0);Fire(I,Entities[I].Inverted()?"OnOpen":"OnClose",A);
        }
    }

    void TimerDue(const Event&V)
    {
        const int I=V.Direct;
        if(V.Serial!=Entities[I].MoveSerial||Entities[I].Disabled)return;
        Fire(I,"OnTimer",I);
        if(Entities[I].Present()&&!Entities[I].Disabled&&V.Serial==Entities[I].MoveSerial)Timer(I);
    }
};
}
