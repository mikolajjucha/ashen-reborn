#pragma once

// The player's objectives for the list under O (AshenInventory.h) and for the
// notices (AshenUse.h). Source sends names only (OB01, Bridge/notices.h); the
// words are ours, for every objective of the thirteen chapters.

#include "CoreMinimal.h"

namespace Ashen {

// Name in lower case, without the "$$$" of a finished one. Null: not known.
inline const TCHAR* GoalText(const FString& Name){
 static const TMap<FString,const TCHAR*> Table={
  {TEXT("l00_obj_orb"),TEXT("Zdobądź Pajęczy Klucz")},
  {TEXT("l00_obj_combine"),TEXT("Włóż klucz do zamka przy drzwiach")},
  {TEXT("l00_obj_crystal"),TEXT("Odszukaj Kryształ Shantiri")},
  {TEXT("l00_obj_objectives"),TEXT("Zamknij listę celów")},
  {TEXT("obj_l01_main"),TEXT("Odszukaj Menelaga i oddaj mu Kryształ Shantiri")},
  {TEXT("obj_l01_primary_01"),TEXT("Ucieknij ghulom")},
  {TEXT("obj_l01_primary_02"),TEXT("Znajdź drogę na mury")},
  {TEXT("obj_l01_primary_03"),TEXT("Pociągnij dźwignię, zanim wejdą ghule")},
  {TEXT("obj_l01_primary_04"),TEXT("Przejmij balistę")},
  {TEXT("obj_l01_primary_05"),TEXT("Ogłusz cyklopa strzałami z balisty")},
  {TEXT("obj_l01_primary_06"),TEXT("Nie pozwól zginąć strażnikowi")},
  {TEXT("obj_l01_primary_follow"),TEXT("Idź za strażnikiem")},
  {TEXT("obj_l01_primary_grab"),TEXT("Złap łańcuch")},
  {TEXT("obj_l2_primary1"),TEXT("Znajdź wejście do rezydencji Menelaga")},
  {TEXT("obj_l2_primary1a"),TEXT("Porozmawiaj z dziewczyną przed bramą")},
  {TEXT("obj_l2_primary1b"),TEXT("Idź za Leanną")},
  {TEXT("obj_l2_primary2"),TEXT("Dostań się do domu Menelaga")},
  {TEXT("obj_l2_primary2b"),TEXT("Odszukaj Menelaga, pewnie jest w swojej sypialni")},
  {TEXT("obj_l2_primary3"),TEXT("Goń ghula!")},
  {TEXT("obj_l2_primary4"),TEXT("Odzyskaj Kryształ!")},
  {TEXT("obj_l2_nochaos5"),TEXT("Nie zrażaj do siebie strażników Stonehelmu, bo nie wykonasz głównego zadania")},
  {TEXT("l03_obj_enter_barn"),TEXT("Zakradnij się do magazynu")},
  {TEXT("l03_obj_enter_hide"),TEXT("Znajdź wejście do kryjówki nekromantów")},
  {TEXT("l03_obj_escape_sewers"),TEXT("Wróć do kanałów i ucieknij z Kryształem Shantiri")},
  {TEXT("l03_obj_arantir_cristal"),TEXT("Odwróć uwagę i ukradnij Kryształ Shantiri tak, by Arantir cię nie zauważył")},
  {TEXT("objective_l4_two"),TEXT("Dostań się na statek")},
  {TEXT("objective_l4_three"),TEXT("Pokonaj czarnych gwardzistów przy balistach")},
  {TEXT("objective_l4_four"),TEXT("Opuść trap na nabrzeże")},
  {TEXT("objective_l4_five"),TEXT("Oczyść nabrzeże i pomost. Leanna ruszy dopiero, gdy będzie bezpiecznie")},
  {TEXT("objective_l4_six"),TEXT("Nie wpuść czarnych gwardzistów na statek")},
  {TEXT("objective_l4_seven"),TEXT("Podnieś kotwicę")},
  {TEXT("objective_l4_eight"),TEXT("Idź za Leanną do kajuty")},
  {TEXT("obj05a_primary_01"),TEXT("Znajdź wejście do świątyni")},
  {TEXT("obj05a_primary_02"),TEXT("Nie pozwól zginąć Leannie")},
  {TEXT("obj05a_primary_03"),TEXT("Zabij orków pilnujących zabudowań przed świątynią")},
  {TEXT("obj05a_primary_04"),TEXT("Otwórz kratę, której dźwignia jest zepsuta")},
  {TEXT("obj05a_primary_04a"),TEXT("Wydostań się z tuneli za pomocą Łuku z Liną")},
  {TEXT("obj05a_primary_05"),TEXT("Ucieknij przed Pao Kai")},
  {TEXT("obj05a_primary_06"),TEXT("Zabij pozostałych orków na swojej drodze")},
  {TEXT("obj05a_primary_08"),TEXT("Idź za Leanną")},
  {TEXT("obj05b_primary_01"),TEXT("Otwórz kratę")},
  {TEXT("obj05b_primary_02"),TEXT("Zabij orków w głównej sali")},
  {TEXT("obj05b_primary_03"),TEXT("Znajdź komnatę kryształu i przywróć świątyni moc")},
  {TEXT("obj05b_primary_04"),TEXT("Wróć do Leanny w głównej sali")},
  {TEXT("obj05b_primary_05"),TEXT("Zabij Pao Kai")},
  {TEXT("obj05b_primary_06"),TEXT("Zbadaj tunel, który odsłoniła Leanna")},
  {TEXT("obj05c_primary_01"),TEXT("Znajdź wyjście z pajęczego leża")},
  {TEXT("obj05c_primary_02"),TEXT("Wydostań się z pajęczej jamy")},
  {TEXT("obj05c_primary_03"),TEXT("Znajdź drogę do górnej świątyni")},
  {TEXT("objective_l06_one"),TEXT("Ucieknij przed olbrzymim czerwiem")},
  {TEXT("objective_l06_three"),TEXT("Dotrzyj do górnej części jamy")},
  {TEXT("objective_l06_five_secondary"),TEXT("Przebij się lub przekradnij przez jaskinię goblinów")},
  {TEXT("objective_l07_one_a_primary"),TEXT("Znajdź pomieszczenie z mechanizmem windy")},
  {TEXT("objective_l07_one_b_primary"),TEXT("Napraw windę")},
  {TEXT("objective_l07_two_primary"),TEXT("Odłóż Kryształ Shantiri na miejsce")},
  {TEXT("objective_l07_three_primary"),TEXT("Pokonaj Aratroka")},
  {TEXT("objective_l07_four_secondary"),TEXT("Otwórz magiczne komnaty Pajęczym Kluczem")},
  {TEXT("objective_l07_five_primary"),TEXT("Znajdź drogę na drugą stronę zabarykadowanych drzwi")},
  {TEXT("obj_l80_primary"),TEXT("Dowiedz się, jak dotrzeć do Czaszki Cieni")},
  {TEXT("obj_l8a_primary"),TEXT("Znajdź Czaszkę Cieni i ucieknij z krypty!")},
  {TEXT("obj_l8b_primary"),TEXT("Znajdź klejnot śmierci, Duszę Staruchy, pod grobem tego, który toczył Wojny Krwi")},
  {TEXT("obj_l8c_primary"),TEXT("Znajdź kamień losu, Oko Dziewicy, ukryty w ścianach krypty")},
  {TEXT("obj_l8d_primary"),TEXT("Znajdź klejnot życia, Serce Matrony, przy upadłym proroku")},
  {TEXT("obj_l8e_primary"),TEXT("Zanieś Duszę Staruchy do posągu pająka")},
  {TEXT("obj_l8f_primary"),TEXT("Zanieś Oko Dziewicy do posągu pająka")},
  {TEXT("obj_l8g_primary"),TEXT("Zanieś Serce Matrony do posągu pająka")},
  {TEXT("obj_l8h_primary"),TEXT("Pokonaj pająki i zdobądź Czaszkę Cieni!")},
  {TEXT("obj_l8cr_primary"),TEXT("Masz Księżycowy Kryształ. Osadź go w głowie posągu pająka")},
  {TEXT("obj_l8cf_primary"),TEXT("Znajdź Księżycowy Kryształ, który otwiera kryptę")},
  {TEXT("obj_l8lich_primary"),TEXT("Pokonaj licza")},
  {TEXT("l9_objective_escape"),TEXT("Znajdź wyjście i ucieknij")},
  {TEXT("l9_objective_recover_gear"),TEXT("Odzyskaj swój ekwipunek")},
  {TEXT("l9_objective_xana_form"),TEXT("Nie pokazuj sojusznikom Postaci Demona, bo staną się wrogami")},
  {TEXT("l10_objective_arantir_find"),TEXT("Odszukaj Arantira i poznaj jego plany")},
  {TEXT("l10_objective_arantir_plan"),TEXT("Arantira nie ma. Przeszukaj jego komnatę i poznaj jego plany")},
  {TEXT("l10_objective_black_orb"),TEXT("Znajdź Czarną Kulę, która otwiera drzwi do laboratorium")},
  {TEXT("l10_objective_escape_portal"),TEXT("Ucieknij przez portal")},
  {TEXT("l10_objective_find_leanna"),TEXT("Odszukaj Leannę")},
  {TEXT("l10_objective_rescue_leanna"),TEXT("Uratuj Leannę")},
  {TEXT("l10_objective_find_orb"),TEXT("Znajdź Czarną Kulę, która otwiera magiczne drzwi nekromantów")},
  {TEXT("l10_objective_lab_door"),TEXT("Otwórz Czarną Kulą drzwi do północnych kwater")},
  {TEXT("l10_objective_enter_necro"),TEXT("Znajdź wejście do siedziby nekromantów")},
  {TEXT("l10_objective_escape_sewers"),TEXT("Wróć kanałami do Stonehelmu")},
  {TEXT("l10_objective_arantir_room"),TEXT("Znajdź komnatę Arantira")},
  {TEXT("l10_objective_activate_portal"),TEXT("Uruchom portal Słowem Mocy z dziennika Arantira")},
  {TEXT("obj_l11b_primary01"),TEXT("Znajdź wejście do nekropolii")},
  {TEXT("obj_l11a_primary02"),TEXT("Nie pozwól zginąć Percy'emu")},
  {TEXT("obj_l11a_primary02_fail"),TEXT("Misja nieudana. Percy nie żyje")},
  {TEXT("obj_l11a_primary03"),TEXT("Przeprowadź Percy'ego przez plac, którego pilnuje cyklop")},
  {TEXT("obj_l11a_optional01"),TEXT("Zabij cyklopa")},
  {TEXT("obj_l11a_primary01"),TEXT("Znajdź wejście do nekropolii")},
  {TEXT("obj_l11a_primary01b"),TEXT("Odszukaj Percy'ego")},
  {TEXT("obj_l11b_primary02"),TEXT("Nie pozwól zginąć Percy'emu")},
  {TEXT("obj_l11c_optional03"),TEXT("Zabij Pao Kai")},
  {TEXT("obj_l11b_primary03"),TEXT("Odszukaj Percy'ego")},
  {TEXT("obj_l11b_primary04"),TEXT("Podnieś poziom wody, by dopłynąć do kraty i wejść do kanałów")},
  {TEXT("obj_l11b_primary04a"),TEXT("Podnieś poziom wody")},
  {TEXT("obj_l11b_primary04b"),TEXT("Dopłyń do kraty i wejdź do kanałów")},
  {TEXT("obj_l11b_optional01"),TEXT("Obmyj się w świętej wodzie Sanktuarium Ylatha, jeśli chcesz uwolnić się od Xany")},
  {TEXT("obj_l11b_optional01a"),TEXT("Przepędź ghule sprzed wejścia do sanktuarium")},
  {TEXT("obj_l11b_optional01b"),TEXT("Znajdź Sanktuarium Ylatha, jeśli chcesz uwolnić się od Xany")},
  {TEXT("obj_l11c_primary01"),TEXT("Znajdź wejście do nekropolii")},
  {TEXT("obj_l11c_primary02"),TEXT("Wejdź do nekropolii")},
  {TEXT("obj_l11c_primary03a"),TEXT("Zabij Leannę")},
  {TEXT("obj_l11c_primary03b"),TEXT("Zabij Leannę")},
  {TEXT("obj_l11c_primary03c"),TEXT("Nie pozwól zginąć Leannie")},
  {TEXT("obj_l12_primary"),TEXT("Odszukaj Arantira i odbierz mu Czaszkę Cieni!")},
  {TEXT("obj_l12_optional1"),TEXT("Wrzuć ciało Ishtvana w Otchłań i uwolnij go od cierpienia")},
  {TEXT("obj_l12_optional2"),TEXT("Porozmawiaj z królem Vradekiem, ojcem Ishtvana i jednym z czterech królów liczów")},
  {TEXT("obj_l12_optional3"),TEXT("Zniszcz trzech pozostałych królów liczów, którzy bronią ostatniej komnaty nekropolii")},
  {TEXT("obj_l12_primary2"),TEXT("Zniszcz czterech królów liczów, którzy zapieczętowali ostatnią komnatę. Tam jest Arantir")},
  {TEXT("obj_l12_primary3"),TEXT("Zdecyduj o swoim losie: użyj Czaszki na ołtarzu i przejmij jej moc albo zanieś ją do piramidy i uwolnij ojca")},
  {TEXT("obj_l12_primary1a"),TEXT("Odszukaj Arantira")},
  {TEXT("obj_l12_primary1b"),TEXT("Zabij Arantira")},
  {TEXT("obj_l12_primary1c"),TEXT("Odzyskaj Czaszkę Cieni")}};
 const TCHAR* const* Found=Table.Find(Name);
 return Found?*Found:nullptr;
}

// OB01 as the two lists of the game, in its order.
struct FGoals {
 struct FGoal {FString Name;bool Done=false;};
 int32 Points=0;
 TArray<FGoal> List[2]; // primary, secondary
 static bool Decode(const uint8* Raw,int32 N,FGoals& Out){
  if(N!=552||FMemory::Memcmp(Raw,"OB01",4)!=0)return false;
  auto At=[Raw](int32 O){return int32(uint32(Raw[O])|uint32(Raw[O+1])<<8|uint32(Raw[O+2])<<16|uint32(Raw[O+3])<<24);};
  FGoals G;
  G.Points=At(12);
  for(int32 L=0;L<2;++L){
   const int32 Count=At(16+4*L);
   if(Count<0||Count>8)return false;
   for(int32 I=0;I<Count;++I){
    FGoal Goal;
    const uint8* Name=Raw+24+(L*8+I)*33;
    for(int32 C=0;C<33&&Name[C];++C)Goal.Name.AppendChar(Name[C]>=32&&Name[C]<127?TCHAR(Name[C]):TEXT('?'));
    Goal.Name.ToLowerInline();
    Goal.Done=Goal.Name.RemoveFromStart(TEXT("$$$"));
    if(!Goal.Name.IsEmpty())G.List[L].Add(MoveTemp(Goal));
   }
  }
  Out=MoveTemp(G);return true;
 }
};

} // namespace Ashen
