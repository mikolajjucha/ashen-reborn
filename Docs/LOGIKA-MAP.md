# Logika map w UE (etap 5, krok 1): cień obok Source

Stan 1.01.2027. `RB_UE_LOGIC=1` włącza liczenie w UE obok Source (domyślnie `0`). Nic nie przejmuje: czyta `console.log` ukrytej gry,
liczy to samo i zapisuje zgodność do `logic.txt` przebiegu (linie `LOGIC …` w `engine.log`). Sprawdzone na CPU; w samej grze jeszcze nie.

## Części
| plik | rola |
|---|---|
| `Unreal/Source/Ashen02/AshenLogicCore.h` | czysty C++: encje, połączenia (opóźnienie, parametr, liczba razy), kolejka zdarzeń, `!activator`/`!caller`/`!self`, `*`, klasy logiki, drzwi |
| `…/AshenLogicShadow.h` | czysty C++: podaje światu fakty z logu, porównuje resztę |
| `…/AshenLogic.h` | warstwa UE (ogon logu) |
| `Tools/logic_export.py` | 32 mapy → `Private/Logic/<mapa>.lg` (dane gry, nie rozpowszechniać); 42 546 encji, 17 248 połączeń |
| `Tools/dev/logic_cpu.cpp` | porównanie na CPU: `g++ -std=c++17 -O2 -I Unreal/Source/Ashen02 Tools/dev/logic_cpu.cpp -o logic_cpu; ./logic_cpu --list 20 Private/Logic <console.log…>` |

Ustalone z logów (ważne dla wierności): połączenia jednego wyjścia odpalają w kolejności **odwrotnej** do mapy; `logic_relay` liczy czas
`EnableRefire` z połączeń pozostałych po odpaleniu; `logic_timer` i koniec ruchu drzwi przychodzą takt po zaokrąglonym czasie; `func_door`
z flagą 1 drukuje `OnClose` przy ruszeniu z pozycji spoczynkowej; droga drzwi = rozmiar bryły z mapy − `lip`; rekord modelu BSP ma 52 bajty.
Zegar porównania: jedna linia `setpos` na takt serwera (15 ms).

## Zgodność (sesja 1.01 18:32, od świeżego startu, bez przerw)
„Do policzenia” to wejścia, których UE nie dostało z Source. Wyjścia liczone = linie `output:` z klas, które liczy UE.

| mapa | wejścia zgodne | brak / nadmiar | wyjścia liczone | czas w ±2 taktach (max) | drzwi, takty |
|---|---|---|---|---|---|
| L00 (417 s) | 939 z 949 (98,9%) | 10 / 8 | 578 z 578 | 98,5% (4) | n 27, 0…+2 |
| L01_A (298 s) | 1249 z 1297 (96,3%) | 48 / 25 | 793 z 795 | 97,3% (6) | n 5, 0…+2 |

Wszystkie sesje `play_*`: L00 12106/12243 (98,9%), L01_A 4827/5019 (96,2%), 375 ruchów drzwi na L00 w −5…+2 taktach.
Po wczytaniu zapisu z **poprzedniej** sesji (stan nieznany) tylko 56% (L00) i 78% (L01_A): przejęcie logiki wymaga własnego zapisu stanu.
Zapisy zrobione w tej samej sesji narzędzie odtwarza.

## Skąd rozbieżności
1. **Przedmiot zniszczony fizycznie lub z kodu gry** (deski, beczka, `Break <- <NULL>`, potem „brak celu”): UE nie widzi zderzeń, więc trzyma encję dalej. Większość braków i nadmiarów L00.
2. **NPC giną lub powstają** (`Balista_Ghouls.*`, `SetHealth <- <NULL>`, `env_explosion <- <NULL>`): fale `npc_template_maker` i wywołania z kodu.
3. **Pociski `boulet_*`/`skyboulet_*`** (L01_A): po drugim i kolejnym przejściu toru Source uznaje część celów za usunięte, UE nie (`impactdecals`, `skybouletsmoke`, `Kill (brak celu)`).
4. **`fissure_timer`**: 10 nadmiarowych `SpawnDust` (2 odpalenia za dużo przed `Kill`); **`GoToDeath.Timer`**: 4 braki z 28.
5. Nie liczone (podawane z Source): losowanie `logic_case`, długość scen i sekwencji, wartość korby `momentary_rot_button`, blokowanie drzwi przez gracza/NPC.

## Drzwi, kraty, pokrywy
Prędkość, droga, czas, `wait`, `dmg`, `forceclosed` i dźwięki są w danych (tabele niżej). Czas z danych zgadza się z chwilą `OnFullyOpen/Closed`
w grze (tabela wyżej). **Położenia w trakcie ruchu nie porównano:** w żadnym z 186 plików `frames.bin` nie ma `EN01`/`GT01`.
Blokowanie nie jest liczone: `dmg`/`forceclosed` mówią, co zrobi Source; w nagranych sesjach nie widać opóźnienia drzwi większego niż 5 taktów.

## Propozycja kroku 2: ruch drzwi i krat rysuje UE
- **Co:** UE dostaje start ruchu (`Open/Close/Toggle` z cienia) i sama interpoluje położenie `func_door`, `func_door_rotating`, `func_movelinear` z czasu z danych; dźwięk ruchu gra z tych samych danych.
- **Zysk:** krata raz ruszona jedzie płynnie także wtedy, gdy Source stoi (autozapis, przycięcia); to samo położenie przyda się kolizjom ruchu gracza w UE (etap 4).
- **Co zostaje w Source:** logika, kolizje, obrażenia, blokowanie. Próbka `EN01` poprawia położenie, gdy różni się po wznowieniu o więcej niż kilka jednostek (blokada, wczytanie).
- **Wyłącznik:** `RB_UE_DOORS=0` wraca do położeń ze Source. **Zapis gry:** bez zmian, UE nie ma własnego stanu; po wczytaniu bierze położenia ze Source.
- **Warunek:** najpierw jedna gra z `RB_UE_LOGIC=1` i nagranie `EN01`, żeby porównać położenie w ruchu. Start ruchu z logu ma opóźnienie klatki; lepiej, by wtyczka wysyłała wejścia i wyjścia z numerem taktu i parametrem (znika też niejednoznaczność logu).
- **Nie teraz:** przejęcie `logic_*` — wymaga blokowania tych wejść w Source i zapisu stanu w UE (etap 6).

## Klasy (32 mapy)
| klasa | sztuk | połączeń wychodzących | przychodzących | stan |
|---|---:|---:|---:|---|
| `logic_relay` | 886 | 4643 | 2045 | gotowe (liczone w UE) |
| `trigger_once` | 784 | 1981 | 243 | obserwowane; usunięcie i Enable liczone |
| `logic_choreographed_scene` | 737 | 984 | 1092 | obserwowane; długość sceny później |
| `logic_branch` | 369 | 721 | 1171 | gotowe (liczone w UE) |
| `trigger_multiple` | 616 | 1370 | 269 | obserwowane z Source |
| `prop_physics` | 2670 | 954 | 600 | obserwowane z Source |
| `scripted_sequence` | 375 | 479 | 531 | obserwowane z Source |
| `prop_dynamic` | 1460 | 382 | 571 | obserwowane z Source |
| `point_template` | 348 | 383 | 399 | gotowe (liczone w UE) |
| `func_door` | 212 | 386 | 388 | gotowe (liczone w UE) |
| `math_counter` | 122 | 272 | 414 | gotowe (liczone w UE) |
| `func_button` | 189 | 515 | 141 | obserwowane z Source |
| `(cel spoza mapy lub kod)` | – | 0 | 631 | obserwowane z Source |
| `ai_goal_patrol` | 482 | 0 | 611 | obserwowane z Source |
| `ambient_generic` | 457 | 0 | 579 | odbiorca: wejście liczone, skutek w Source |
| `func_door_rotating` | 263 | 264 | 280 | gotowe (liczone w UE) |
| `mm_player_inputs` | 51 | 57 | 474 | obserwowane z Source |
| `func_physbox` | 302 | 159 | 350 | obserwowane z Source |
| `func_breakable` | 323 | 286 | 189 | obserwowane z Source |
| `env_tonemap_controller` | 33 | 0 | 443 | odbiorca: wejście liczone, skutek w Source |
| `env_smokestack` | 376 | 0 | 427 | odbiorca: wejście liczone, skutek w Source |
| `logic_case` | 89 | 300 | 107 | gotowe (liczone w UE) |
| `logic_auto` | 125 | 399 | 0 | gotowe (liczone w UE) |
| `npc_template_maker` | 91 | 136 | 206 | później (fale NPC, etap 8) |
| `logic_timer` | 73 | 169 | 144 | gotowe (liczone w UE) |
| `path_track` | 469 | 303 | 8 | obserwowane; tor później |
| `func_brush` | 623 | 11 | 258 | obserwowane; stan Enable/Disable liczony |
| `ai_relationship` | 277 | 2 | 231 | obserwowane z Source |
| `func_areaportal` | 976 | 0 | 223 | obserwowane z Source |
| `logic_compare` | 27 | 104 | 115 | gotowe (liczone w UE) |
| `npc_human_guard` | 44 | 87 | 101 | obserwowane z Source |
| `env_shake` | 97 | 0 | 180 | odbiorca: wejście liczone, skutek w Source |
| `func_tracktrain` | 56 | 0 | 171 | później (ruch po torze) |
| `func_rot_button` | 82 | 78 | 92 | później |
| `env_sprite` | 1103 | 0 | 169 | odbiorca: wejście liczone, skutek w Source |
| `env_soundscape` | 397 | 0 | 160 | odbiorca: wejście liczone, skutek w Source |
| `logic_branch_listener` | 98 | 147 | 6 | gotowe (liczone w UE) |
| `npc_necro_guard` | 84 | 89 | 57 | obserwowane z Source |
| `func_tank` | 8 | 143 | 1 | obserwowane z Source |
| `env_hudhint` | 102 | 0 | 142 | odbiorca: wejście liczone, skutek w Source |
| `aiscripted_schedule` | 67 | 33 | 100 | obserwowane z Source |
| `move_ropeserver` | 150 | 56 | 76 | odbiorca: wejście liczone, skutek w Source |
| `!activator / !self` | – | 0 | 130 | obserwowane z Source |
| `momentary_rot_button` | 29 | 94 | 35 | później (wartość obrotu) |
| `env_entity_maker` | 33 | 49 | 65 | później (jak point_template) |
| `trigger_look` | 42 | 92 | 18 | obserwowane z Source |
| `npc_orc_sword` | 46 | 62 | 47 | obserwowane z Source |
| `npc_villager_male` | 37 | 47 | 60 | obserwowane z Source |
| `npc_worm` | 1 | 21 | 81 | obserwowane z Source |
| `npc_ghoul` | 58 | 46 | 56 | obserwowane z Source |
| `func_rotating` | 49 | 0 | 101 | później |
| `env_physimpact` | 76 | 0 | 101 | odbiorca: wejście liczone, skutek w Source |
| `env_fog_controller` | 30 | 0 | 98 | odbiorca: wejście liczone, skutek w Source |
| `logic_autosave` | 24 | 0 | 95 | gotowe (odbiorca), zapis robi Source |
| `player_loadsaved` | 51 | 0 | 94 | obserwowane z Source |
| `mm_book` | 106 | 16 | 78 | obserwowane z Source |
| `info_node_hint` | 871 | 90 | 2 | obserwowane z Source |
| `npc_goblin` | 44 | 79 | 11 | obserwowane z Source |
| `env_fade` | 38 | 21 | 68 | gotowe (liczone w UE) |
| `trigger_changelevel` | 79 | 73 | 12 | gotowe (liczone w UE) |
| `env_fire` | 317 | 6 | 71 | odbiorca: wejście liczone, skutek w Source |
| `npc_undead` | 73 | 26 | 45 | obserwowane z Source |
| `info_node_mm_link_controller` | 88 | 0 | 70 | obserwowane z Source |
| `npc_Leanna` | 11 | 35 | 31 | obserwowane z Source |
| `point_teleport` | 47 | 0 | 60 | odbiorca: wejście liczone, skutek w Source |
| pozostałe (155 klas, każda <60) | 18172 | 598 | 1424 | głównie odbiorcy i źródła z Source |

Połączenia wychodzące z klas liczonych w UE: 7882 z 17248 (46%).

### Ruch: l00
| nazwa | klasa | droga | prędkość | czas s | wait | blokada | dźwięk ruchu / stopu |
|---|---|---:|---:|---:|---:|---|---|
| socle_end.combine | door_rotating | 90° | 35 | 2.6 | 4 | zatrzymuje/cofa | SpiderKey_Turning / SpiderKey_Trig |
| door04.door | door | 64 | 10 | 6.4 | -1 | dmg 50, forceclosed | Door_Stone_Opening / Door_Stone_StopOpenClose |
| door02.trap | door | 2 | 100 | 0.0 | -1 | zatrzymuje/cofa | Trap_Triggered |
| crystal_up_and_down | door | 2 | 0.6 | 3.3 | 4 | zatrzymuje/cofa | – |
| door05.door | door | 184 | 300 | 0.6 | -1 | dmg 50, forceclosed | Porticullis_Huge_Opening / Porticullis_Huge_StopOpen |
| door06.door | door | 184 | 15 | 12.3 | -1 | dmg 50, forceclosed | Porticullis_Regular_Opening / Porticullis_Regular_StopClose |
| door01.door | door | 64 | 10 | 6.4 | -1 | dmg 50, forceclosed | Door_Stone_Opening / Door_Stone_StopOpenClose |
| socle_start.combine | door_rotating | 90° | 35 | 2.6 | 4 | zatrzymuje/cofa | SpiderKey_Turning / SpiderKey_Trig |
| door02.door | door | 320 | 300 | 1.1 | -1 | zatrzymuje/cofa | Porticullis_Huge_Opening / Porticullis_Huge_StopOpen |

### Ruch: l01_a
| nazwa | klasa | droga | prędkość | czas s | wait | blokada | dźwięk ruchu / stopu |
|---|---|---:|---:|---:|---:|---|---|
| Grangedoor | door_rotating | 90° | 100 | 0.9 | -2 | zatrzymuje/cofa | Door_Regular_Opening / Door_Regular_StopOpen |
| room07.door.01 | door | 156 | 125 | 1.2 | -1 | dmg 50, forceclosed | Porticullis_Regular_Opening / Porticullis_Regular_StopOpen |
| Room04.door.01 | door | 124 | 300 | 0.4 | -1 | forceclosed | Porticullis_Regular_Opening / Porticullis_Regular_StopOpen |
| room03.top_planks.door | door | 19 | 150 | 0.1 | 4 | zatrzymuje/cofa | – |
| Room04.door.02 | door | 132 | 250 | 0.5 | -1 | dmg 999, forceclosed | Porticullis_Regular_Opening / Porticullis_Regular_StopOpen |
| room05.door.02 | door_rotating | 90° | 100 | 0.9 | 4 | zatrzymuje/cofa | Door_Regular_Opening / Door_Regular_StopOpen |
| room01.door.02 | door_rotating | 90° | 25 | 3.6 | -1 | zatrzymuje/cofa | – |
| OneWayDoor1 | door_rotating | 90° | 140 | 0.6 | -1 | zatrzymuje/cofa | Door_Regular_Opening / Door_Regular_StopOpen |
| door_rot_villager_female_window | door_rotating | 120° | 100 | 1.2 | -1 | zatrzymuje/cofa | – |
| room01.door.01 | door_rotating | 90° | 25 | 3.6 | -1 | zatrzymuje/cofa | – |
| fD_desc01 | door | 23 | 60 | 0.4 | 4 | zatrzymuje/cofa | – |
| fD_desc01 | door | 23 | 60 | 0.4 | 4 | zatrzymuje/cofa | – |
| fD_desc01 | door | 11 | 60 | 0.2 | 4 | zatrzymuje/cofa | – |
| fD_desc01 | door | 23 | 60 | 0.4 | 4 | zatrzymuje/cofa | – |
| boulet_6_doors | door | 7 | 100 | 0.1 | -1 | zatrzymuje/cofa | – |
| boulet_6_doors | door | 11 | 100 | 0.1 | -1 | zatrzymuje/cofa | – |
| hourd_choute_door | door | 257 | 250 | 1.0 | -1 | forceclosed | – |
| Manivelle1.door | movelinear | 100 | 100 | 1.0 | – | zatrzymuje/cofa | Porticullis_Regular_Opening / Porticullis_Regular_StopOpen |
| LockedDoor2 | door_rotating | 90° | 100 | 0.9 | -1 | zatrzymuje/cofa | Door_Regular_Opening / Door_Regular_StopOpen |

Wszystkie mapy: 488 ruchomych brył; z dźwiękiem ruchu 366; z `dmg`>0 63; `forceclosed` 113; bez wymiarów 0.
