// Runs AshenLogic::World beside Source from the lines of console.log (developer 2)
// and counts how far both agree. Pure C++, shared by UE and the CPU test.
//
// Given to the world (facts only Source knows): outputs of classes it does not
// compute (triggers, NPCs, scenes, buttons, physics), a player opening a door,
// random picks, and inputs the game code sends without a connection.
// Everything else it has to produce itself; that part is what gets scored.
// Clock: one "setpos" line per server tick (ashen_cmd).
#pragma once
#include "AshenLogicCore.h"

namespace AshenLogic
{
struct Score
{
    std::string Map,Kind;
    int Ticks=0;
    int Inputs=0,Given=0,Computable=0,Matched=0,Missing=0,Extra=0;   // "input" lines
    int Outputs=0,OutputsMatched=0,OutputsExtra=0;                   // computed "output:" lines
    int Near=0,Ordered=0,OrderPairs=0,Unknown=0,FromCode=0,PlayerDoors=0;
    std::vector<int>Shift,DoorShift;                                 // engine - Source, ticks
    std::map<std::string,int>Lost,Surplus;
};

class Shadow
{
public:
    // Text of Private/Logic/<map in lower case>.lg; false: no data for the map.
    std::function<bool(const std::string&,std::string&)>ReadMap;
    // A finished segment (one map load) with its score.
    std::function<void(const Score&)>OnScore;
    std::function<void(const std::string&)>OnUnknown;   // an output line not in the data

    World Logic;

    void Feed(const std::string&Raw)
    {
        std::string Line=Raw;
        while(!Line.empty()&&(Line.back()=='\r'||Line.back()=='\n'))Line.pop_back();
        ++LineNumber;
        if(Starts(Line,"Removing from action list"))return;
        if(Starts(Line,"output: (")){OutputLine(Line);return;}
        Flush();
        if(Starts(Line,"setpos "))Tick();
        else if(Starts(Line,"input "))InputLine(Line);
        else if(Starts(Line,"unhandled input: ("))UnhandledLine(Line);
        else if(Line.find(" unpaused the game")!=std::string::npos)Paused=false;
        else if(Line.find(" paused the game")!=std::string::npos)Paused=true;
        else if(Starts(Line,"Spawn Server "))Spawn(Line.substr(13));
        else if(Starts(Line,"Loading game from SAVE"))PendingLoad=SaveName(Line);
        else if(Starts(Line,"Saving game to SAVE")&&Active)Saves[SaveName(Line)]={Map,Logic};
    }

    // Close the running segment and report it.
    void Finish()
    {
        Flush();
        if(!Active)return;
        Active=false;
        if(OnScore)OnScore(Current());
    }

    // Score of the running segment up to now.
    Score Current()const
    {
        Score S=Base;S.Ticks=T;
        // Events may still wait at the end: only compare what Source had time for.
        std::vector<std::pair<const Record*,const Record*>>Pairs;
        Match(LogInputs,OurInputs,[&](const Record*L,const Record*E)
        {
            if(L&&E)
            {
                if(E->Given){++S.Given;return;}
                ++S.Matched;const int D=E->Tick-L->Tick;S.Shift.push_back(D);S.Near+=std::abs(D)<=2;
                Pairs.emplace_back(L,E);
            }
            else if(L){++S.Missing;++S.Lost[L->Label];}
            else if(!E->Given&&E->Tick<T-Window){++S.Extra;++S.Surplus[E->Label];}
        });
        S.Inputs=int(LogInputs.size());S.Computable=S.Matched+S.Missing;
        std::sort(Pairs.begin(),Pairs.end(),[](const auto&A,const auto&B){return A.first->Line<B.first->Line;});
        for(size_t I=1;I<Pairs.size();++I)
        {
            ++S.OrderPairs;S.Ordered+=Pairs[I].second->Line>Pairs[I-1].second->Line;
        }
        Match(LogOutputs,OurOutputs,[&](const Record*L,const Record*E)
        {
            if(L)++S.Outputs;
            if(L&&E){++S.OutputsMatched;if(L->Door)S.DoorShift.push_back(E->Tick-L->Tick);}
            else if(E&&E->Tick<T-Window)++S.OutputsExtra;
        });
        return S;
    }

private:
    static constexpr int Window=200;   // 3 s: the widest shift still counted as the same event

    struct Record
    {
        std::string Key,Label;int Tick=0;uint64_t Line=0;bool Given=false,Door=false;
    };
    struct Out{std::string Class,Name,Target,Input;float Delay=0;};
    struct Save{std::string Map;World State;};

    bool Active=false,Paused=false,AutoFired=false;
    MapLoad Kind=MapLoad::NewGame;
    std::string Map,PendingLoad;
    int T=0;uint64_t LineNumber=0,Executed=0;
    Score Base;
    std::vector<Record>LogInputs,OurInputs,LogOutputs,OurOutputs;
    std::vector<Out>Group;
    std::vector<std::pair<std::string,std::string>>Awaited;   // (target, input) to take from Source
    std::vector<int>Spent;             // trigger_once that fired this tick
    std::set<std::pair<std::string,std::string>>Wired;  // (target pattern, input) of any connection
    std::map<std::string,Save>Saves;

    static bool Starts(const std::string&S,const char*P){return S.rfind(P,0)==0;}

    static std::string SaveName(const std::string&Line)
    {
        const size_t At=Line.find("SAVE");if(At==std::string::npos)return std::string();
        std::string N=Line.substr(At+5);const size_t Dot=N.find(".sav");
        return Lower(Dot==std::string::npos?N:N.substr(0,Dot));
    }

    static std::string Value(const std::string&P){double V;return Number(P,V)?Text(V):Lower(P);}

    template<class F>static void Match(const std::vector<Record>&L,const std::vector<Record>&E,F&&Take)
    {
        std::map<std::string,std::pair<std::vector<const Record*>,std::vector<const Record*>>>By;
        for(const Record&R:L)By[R.Key].first.push_back(&R);
        for(const Record&R:E)By[R.Key].second.push_back(&R);
        for(const auto&K:By)
        {
            const auto&A=K.second.first;const auto&B=K.second.second;size_t I=0,J=0;
            while(I<A.size()||J<B.size())
            {
                if(I==A.size())Take(nullptr,B[J++]);
                else if(J==B.size())Take(A[I++],nullptr);
                else if(B[J]->Tick<A[I]->Tick-Window)Take(nullptr,B[J++]);
                else if(B[J]->Tick>A[I]->Tick+Window)Take(A[I++],nullptr);
                else Take(A[I++],B[J++]);
            }
        }
    }

    void Tick()
    {
        if(!Active||Paused)return;
        ++T;Logic.Now+=TickSeconds;
        for(int I:Spent)Logic.Remove(I);
        Spent.clear();
        Logic.Service();
    }

    void Spawn(const std::string&Rest)
    {
        Finish();
        const std::string Load=PendingLoad;PendingLoad.clear();
        const size_t Colon=Rest.find(':');
        Map=Lower(Rest.substr(0,Colon));
        Kind=!Load.empty()?MapLoad::Load:Colon!=std::string::npos?MapLoad::Transition:MapLoad::NewGame;
        Base=Score();Base.Map=Map;
        Base.Kind=Kind==MapLoad::NewGame?"nowa gra":Kind==MapLoad::Transition?"przejscie":"wczytanie";
        T=0;Paused=false;AutoFired=false;Executed=0;
        LogInputs.clear();OurInputs.clear();LogOutputs.clear();OurOutputs.clear();Group.clear();Spent.clear();Awaited.clear();
        std::string Data;std::vector<Entity>Entities;
        Active=ReadMap&&ReadMap(Map,Data)&&ParseMap(Data,Entities);
        if(!Active)return;
        Wired.clear();
        for(const Entity&E:Entities)
            for(const Connection&C:E.Out)if(C.On)Wired.insert({Lower(C.Target),Lower(C.Input)});
        const auto Found=Load.empty()?Saves.end():Saves.find(Load);
        if(Found!=Saves.end()&&Found->second.Map==Map){Logic=Found->second.State;Base.Kind="wczytanie (stan z zapisu)";AutoFired=true;}
        else
        {
            Entity Player;Player.Class="player";Player.Name="";Entities.push_back(Player);
            Logic.Load(std::move(Entities));
            if(Kind==MapLoad::Load)Base.Kind="wczytanie (stan nieznany)";
        }
        Hook();
    }

    void Hook()
    {
        Logic.OnInput=[this](const Event&V,const Entity&E)
        {
            const std::string Name=E.DebugName();
            OurInputs.push_back({"I|"+Lower(Name)+"|"+Lower(V.Input)+"|"+Value(V.Param),
                Name+"."+V.Input+" <- "+(V.HasCaller?V.CallerName:"<NULL>"),T,++Executed,V.From==Origin::Given,false});
        };
        Logic.OnUnhandled=[this](const Event&V)
        {
            OurInputs.push_back({"U|"+Lower(V.Target)+"|"+Lower(V.Input),
                V.Target+"."+V.Input+" (brak celu)",T,++Executed,V.From==Origin::Given,false});
        };
        Logic.OnFire=[this](const Entity&E,const Connection&C,Origin From)
        {
            if(From==Origin::Given)return;
            OurOutputs.push_back({OutKey(E.Class,E.Name,C.Target,C.Input),
                E.Class+" "+E.Name+"."+C.Output,T,++Executed,false,E.Door()});
        };
    }

    static std::string OutKey(const std::string&Class,const std::string&Name,const std::string&Target,const std::string&Input)
    {
        return Lower(Class+"|"+Name+"|"+Target+"|"+Input);
    }

    void OutputLine(const std::string&Line)
    {
        if(!Active)return;
        // output: (class,name) -> (target,input[,delay])
        const size_t Mid=Line.find(") -> (");
        if(Mid==std::string::npos)return;
        const std::vector<std::string>A=Split(Line.substr(9,Mid-9),',');
        const std::string Tail=Line.substr(Mid+6,Line.rfind(')')-Mid-6);
        const std::vector<std::string>B=Split(Tail,',');
        if(A.size()<2||B.size()<2)return;
        Out O{A[0],A[1],B[0],B[1],B.size()>2?float(std::atof(B[2].c_str())):0.f};
        if(!Group.empty()&&(Group[0].Class!=O.Class||Group[0].Name!=O.Name))Flush();
        Group.push_back(O);
    }

    static bool Computes(const Entity&E,const std::string&Output)
    {
        const std::string N=Lower(Output);const std::string&C=E.Class;
        if(N.compare(0,6,"onuser")==0)return true;
        if(C=="logic_relay"||C=="logic_branch"||C=="logic_branch_listener"||C=="logic_compare"||
           C=="math_counter"||C=="logic_auto"||C=="point_template"||C=="env_fade"||C=="trigger_changelevel")
            return true;
        if(C=="logic_case")return !E.Bool;               // Bool: last pick was random
        if(C=="logic_timer")return E.Num("userandomtime")==0;
        if(E.Door())return N=="onopen"||N=="onclose"||N=="onfullyopen"||N=="onfullyclosed";
        return false;
    }

    static bool Fits(const Connection&C,const Out&O)
    {
        return C.On&&C.Times&&Same(C.Target,O.Target)&&Same(C.Input,O.Input)&&std::fabs(C.Delay-O.Delay)<=.051f;
    }

    // One Source FireOutput prints all its connections together: find the entity
    // and output that explain most lines of the group, then the rest.
    void Flush()
    {
        if(Group.empty()||!Active){Group.clear();return;}
        std::vector<Out>Lines;Lines.swap(Group);
        // Alive entities first; one we think gone may still speak (a relay that
        // fires once is removed before Source prints it, a maker's NPC reborn).
        std::vector<int>Candidates,Gone;
        for(size_t I=0;I<Logic.Entities.size();++I)
        {
            const Entity&E=Logic.Entities[I];
            if(!E.Dormant&&E.Class==Lines[0].Class&&Same(E.Name,Lines[0].Name))(E.Alive?Candidates:Gone).push_back(int(I));
        }
        if(Lines[0].Class=="logic_auto"&&!AutoFired){AutoFired=true;Logic.FireAuto(Kind);Logic.Service();}
        bool Traveller=false;
        while(!Lines.empty())
        {
            int Best=-1;std::string Name;std::vector<std::pair<int,size_t>>Use;
            for(int I:Candidates)
            {
                const Entity&E=Logic.Entities[I];
                std::set<std::string>Names;
                for(const Connection&C:E.Out)Names.insert(Lower(C.Output));
                for(const std::string&N:Names)
                {
                    std::vector<std::pair<int,size_t>>Taken;std::vector<bool>Used(Lines.size(),false);
                    // A computed connection may already have spent its last time
                    // in our world: identify it by data, not by what is left.
                    for(size_t K=0;K<E.Out.size();++K)
                    {
                        Connection C=E.Out[K];
                        if(Lower(C.Output)!=N)continue;
                        if(Computes(E,C.Output))C.Times=-1;
                        for(size_t L=0;L<Lines.size();++L)
                            if(!Used[L]&&Fits(C,Lines[L])){Used[L]=true;Taken.emplace_back(int(K),L);break;}
                    }
                    if(Taken.size()>Use.size()){Use=Taken;Best=I;Name=N;}
                }
            }
            if(Best<0)
            {
                if(!Gone.empty()){Candidates.swap(Gone);Gone.clear();continue;}
                if(Traveller)break;
                // Source may name someone else than the owner: a path point or a
                // sequence is printed as the NPC that ran it, a breaking brush
                // loses its name. Any entity we do not compute may be meant.
                Traveller=true;Candidates.clear();
                for(size_t I=0;I<Logic.Entities.size();++I)
                {
                    const Entity&E=Logic.Entities[I];
                    if(!E.Dormant&&E.Class.compare(0,6,"logic_")&&E.Class!="math_counter")Candidates.push_back(int(I));
                }
                continue;
            }
            const Entity&E=Logic.Entities[Best];
            const bool Own=Computes(E,Name),Door=E.Door();
            // A player (or NPC) used a door: Source says it moves, we follow and
            // still compute the rest of the way.
            bool Used=false;
            const bool Opens=(Name=="onopen")!=E.Inverted();
            if(Own&&Door&&(Name=="onopen"||Name=="onclose")&&!Logic.Expects(Best,Opens))
            {
                Used=true;++Base.PlayerDoors;Logic.Move(Best,Opens);
            }
            for(const auto&P:Use)
            {
                const Out&O=Lines[P.second];
                if(Used)continue;
                if(Own)
                    LogOutputs.push_back({OutKey(O.Class,O.Name,O.Target,O.Input),O.Class+" "+O.Name+"."+Name,T,LineNumber,false,Door});
                // Same target and input with different values (OnStartOneTouch 1,
                // OnEndTouchAll 0), or a value the output carries (Position): the
                // line does not say which, its "input" line will.
                else if(Ambiguous(Logic.Entities[Best],P.first,O))
                    Awaited.emplace_back(O.Target,Lower(O.Input));
                else Logic.FireOne(Best,P.first,World::Player,std::string(),Origin::Given);
            }
            // Gone after this tick; OnStartTouch and OnTrigger come in one group.
            // A broken thing leaves the map; only Source knows when it breaks.
            if(!Own&&(Logic.Entities[Best].Class=="trigger_once"||Name=="onbreak"))Spent.push_back(Best);
            std::vector<Out>Left;
            for(size_t L=0;L<Lines.size();++L)
            {
                bool Taken=false;for(const auto&P:Use)Taken|=P.second==L;
                if(!Taken)Left.push_back(Lines[L]);
            }
            Lines.swap(Left);
        }
        // Not in the data of any present entity: still a fact from Source.
        for(const Out&O:Lines)
        {
            ++Base.Unknown;if(OnUnknown)OnUnknown(O.Class+" "+O.Name+" -> "+O.Target+"."+O.Input+" +"+Text(O.Delay));
            Event V;V.Time=Logic.Now+O.Delay;V.Target=O.Target;V.Input=O.Input;V.CallerName=O.Name;V.HasCaller=true;
            V.Activator=World::Player;V.From=Origin::Given;Logic.Push(V);
        }
        Logic.Service();
    }

    static bool Ambiguous(const Entity&E,int Index,const Out&O)
    {
        const Connection&C=E.Out[Index];
        if(C.Param.empty()&&(Same(C.Output,"Position")||Same(C.Output,"OnSpawnNPC")))return true;
        for(const Connection&D:E.Out)if(Fits(D,O)&&D.Param!=C.Param)return true;
        return false;
    }

    bool IsWired(const std::string&Target,const std::string&Input)const
    {
        const std::string T0=Lower(Target),In=Lower(Input);
        const size_t Amp=T0.rfind('&');
        const std::string Plain=Amp==std::string::npos?T0:T0.substr(0,Amp);
        std::string Class;
        for(const Entity&E:Logic.Entities)if(E.Present()&&Same(E.DebugName(),Target)){Class=Lower(E.Class);break;}
        for(const auto&W:Wired)
            if(W.second==In&&(W.first[0]=='!'||NameMatch(W.first,Plain)||(!Class.empty()&&W.first==Class)))return true;
        return false;
    }

    void InputLine(const std::string&Line)
    {
        if(!Active)return;
        const size_t Colon=Line.find(": ",6);
        if(Colon==std::string::npos)return;
        const size_t Open=Line.find('(',Colon+2),Close=Line.rfind(')');
        if(Open==std::string::npos||Close==std::string::npos||Close<Open)return;
        const size_t Dot=Line.rfind('.',Open);
        if(Dot==std::string::npos||Dot<Colon+2)return;
        const std::string Caller=Line.substr(6,Colon-6),Target=Line.substr(Colon+2,Dot-Colon-2),
            Input=Line.substr(Dot+1,Open-Dot-1),Param=Line.substr(Open+1,Close-Open-1);
        const std::string In=Lower(Input);
        const bool Internal=In=="enablerefire"||In=="_onlogicbranchchanged";
        bool Give=false;
        for(auto It=Awaited.begin();It!=Awaited.end();++It)
            if(It->second==In&&(It->first[0]=='!'||NameMatch(It->first,Target))){Give=true;Awaited.erase(It);break;}
        // Sent by game code: nothing of ours could have produced it.
        if(!Give&&!Internal&&!IsWired(Target,Input)){Give=true;++Base.FromCode;}
        if(Give)
        {
            Event V;V.Time=Logic.Now;V.Target=Target;V.Input=Input;V.Param=Param;V.From=Origin::Given;
            V.CallerName=Caller=="<NULL>"?std::string():Caller;V.HasCaller=Caller!="<NULL>";
            Logic.Push(V);
        }
        LogInputs.push_back({"I|"+Lower(Target)+"|"+In+"|"+Value(Param),Target+"."+Input+" <- "+Caller,T,LineNumber,false,false});
        if(Give)Logic.Service();
    }

    void UnhandledLine(const std::string&Line)
    {
        if(!Active)return;
        // unhandled input: (Input) -> (target), from (class,name); target entity not found
        const size_t Open=Line.find('('),Mid=Line.find(") -> ("),End=Line.find("), from");
        if(Open==std::string::npos||Mid==std::string::npos||End==std::string::npos)return;
        const std::string Input=Line.substr(Open+1,Mid-Open-1),Target=Line.substr(Mid+6,End-Mid-6);
        // Game code (no target, or the player's own spawn output): not map logic.
        if(Target.empty()||Line.find("from (player,")!=std::string::npos)return;
        LogInputs.push_back({"U|"+Lower(Target)+"|"+Lower(Input),Target+"."+Input+" (brak celu)",T,LineNumber,false,false});
    }
};
}
