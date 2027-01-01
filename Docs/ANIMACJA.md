# Kontrakt animacji: Source steruje, UE odtwarza szkielet

Stan: projekt z 31.12.2026, w budowie. Koordynator: wątek „Tekstury i port Source–UE5”.

## Dlaczego

- Obecne ręce i NPC to osobna siatka na każdą klatkę, dobierana heurystyką. Bridge nie wysyła animacji.
- `first_basic.mdl` jest modelem widoku z kością kamery `SK_Camera_Eyes` (indeks 3; oś X = przód,
  Y = dół, Z = lewo). Eksportery odejmują w każdej klatce tylko jej pozycję, pomijają obrót
  i dodają ręcznie dobrane `[17,0,10]`. Dlatego odcięte końce rękawów wchodzą w kadr.
- Zmierzono 34 klipy bez tarczy przy 16:9 (liczba klipów z widoczną otwartą krawędzią modelu):

| Układ | tan pionowy 0,687 (FOV 85°) | tan pionowy 0,382 (FOV 54°) |
|---|---:|---:|
| `origin` — początek modelu = kamera | 19 | 9 |
| `delta` — jak origin, z ruchem kości kamery względem spoczynku (basic, sekwencja 18, klatka 0) | 16 | 0 |
| `bone` — kamera = kość z obrotem | 0 | 0 |

Domyślne `viewmodel_fov` w `client.dll` to 85, więc wariant 54° odpada. W natywnym kadrze 4:3 przy 85°
`delta` i `bone` nie pokazują krawędzi w żadnym klipie, a `origin` w 10 z 34. W `bone` dłonie w spoczynku
są całkiem poza kadrem, dlatego przyjęto **`delta` z FOV 85°** (do 31.12.2026; zastąpiony, zob. niżej):
`punkt_kamery = kamera_spoczynku @ inv(kamera_pozy) @ punkt`, z obrotem. Przy 16:9 na bocznym skraju
szybkich ciosów może mignąć krawędź, której gra w 4:3 nie pokazywała.

### Kadr rąk według gry (od 31.12.2026, `RB_HANDS_CAM=0` przywraca `delta`)

Źródło: `C_BaseViewModel::CalcViewModelView` (client.dll 242044e0), stan z serwera 224394b0.

- Punkt oka w modelu widoku jest stały: załącznik `CameraAdd` w pozie startowej (2,13; 0; 9,01),
  odczytany raz przy tworzeniu encji (server.dll 223dd286). Animacja kości `SK_Camera_Eyes` nie ma wpływu.
- Model przejmuje część pitch widoku zależnie od `m_eResetFirstToView`: 0,4 w spoczynku, 0,8 w paradzie,
  1,0 w ciosach. Zmiana udziału 4/s. Yaw dogania widok z szybkością 20/s.
- FOV rąk i świata: 85° przy 4:3, ta sama korekta proporcji; bliska płaszczyzna 1, głębia rąk 0–0,1.
- Bez broni ramiona rysuje ciało (LOD 2 `player_basic`), z bronią LOD 1 bez ramion i model widoku.
- Na linie oko = stopy + 61,065 wzdłuż liny, ręce z ciała w surowej pozie klipu.
- Dobicie na ziemi (stan 3): głowa pochyla się o 48° (`player_head_mvt`), ręce zostają przy kątach myszy.

`hand.bin` (HV01, `RB_HANDS_LOG=0` wyłącza) zapisuje obok `an01.bin` 192-bajtowe wiersze: `u32` magic, rozmiar,
seq, ms; `i32` stan, akcja; wektory v_angle, pozycja i kąty głowy, pozycja i kąty ciała, oko i jego kąty; `f32`
FOV świata i rąk; `u32` czy jest model; wektory pozycja, kąty, CameraAdd w świecie i lokalnie, ostatnie kąty;
`f32` udział yaw i pitch; `u32` uchwyt liny.

### Oko gracza i zwolnione tempo (31.12.2026)

- PS01 niesie oko, które gra naprawdę rysuje: do świeżej próbki serwera bridge dodaje przesunięcie oka
  w głowie (`CameraAdd`, ok. 9 jednostek) i ruch głowy akcji (`PlayerHeadMvt`), czytane z klienta
  (`MainViewOrigin/Angles` 0x42e9c8/0x42e9d4 minus `v_angle` +0x232c). W finisherze (akcja 244) kąty są wprost
  z klienta. `RB_HEAD=0` przywraca oko serwera; zmienna musi być ta sama dla bridge i UE.
- Finisher zwalnia zegar gry (`mm_host_timescale`, server.dll 22147689; engine.dll 200cde9e). Source rysuje
  dalej z pełną szybkością, ale wtyczka próbkuje raz na tick serwera, czyli co ok. 150 ms.
  Jeden krok `q` = 15 ms czasu gry.
- `AshenSlow.h` odtwarza finisher w czasie gry z opóźnieniem 45 ms gry. Pozy, kamera, miecz, krew, odłamki
  i cząstki dostają ten sam zwolniony krok. Poza finisherem ścieżka jest dotychczasowa. `RB_SLOWMO=0` wyłącza.

## RIG1 — plik szkieletu (little endian, jednostki i osie Source)

`Private/L00Rig/<nazwa>.rig`, tworzy `Tools/rig_export.py`.

1. Nagłówek: `char[4] "RIG1"`, następnie u32: wersja=1, kości, wierzchołki, indeksy, sekcje, punkty, klipy.
2. Kość (84 B): `char name[32]`, `i32 parent`, `f32 poseToBone[12]` (3×4, wierszami).
3. Wierzchołek (52 B): `f32 pos[3]`, `f32 normal[3]`, `f32 uv[2]`, `u8 bone[4]`, `f32 weight[4]`.
   Wagi sumują się do 1; nieużywane mają 0.
4. Indeksy `u32`, uzwojenie takie jak w `model.data` (Source).
5. Sekcja (72 B): `char material[64]`, `u32 first`, `u32 count`.
6. Punkt zaczepienia (84 B): `char name[32]`, `i32 bone`, `f32 local[12]`.
7. Klip (92 B): `char name[64]`, `i32 anim` (indeks deskryptora), `f32 fps`, `u32 frames`,
   `u32 flags` (bit 0: pętla), `u32 source` (numer pliku animacji), `u64 offset` od początku pliku.
8. Dane klipu: na klatkę i kość `f32 pos[3]`, `f32 quat[4]` (x,y,z,w) względem rodzica.

`Private/L00Rig/manifest.json`: model → plik oraz `sequences`: tablica indeksowana sieciowym
`m_nSequence` (kolejność modelu wirtualnego z dołączonymi MDL), wpis `{label, activity, clip, loop, grid}`.
`clip` to indeks klipu; dla mieszanek `grid` zawiera wszystkie klipy, a `clip` klip środkowy.

## AN01 — animacja na żywo (Bridge → UE, UDP 127.0.0.1:28021, little endian)

Nagłówek 16 B: `char[4] "AN01"`, `u32 q` (rosnący), `u32 ms` (GetTickCount), `u32 count` (0–32).
Rekord 64 B:

| Przesunięcie | Pole |
|---:|---|
| 0 | `i32 id`, `i32 serial` (jak w RB01) |
| 8 | `u32 model` — FNV-1a 32 z małych liter ścieżki MDL z ukośnikami `/` |
| 12 | `i32 sequence` (`m_nSequence`) |
| 16 | `f32 cycle` 0–1, `f32 rate` (`m_flPlaybackRate`) |
| 24 | `u32 flags`: 1 = model widoku gracza, 2 = cycle wiarygodny, 4 = umierający lub martwy, 8 = niewidoczny, 16 = ciało gracza, 32/64 = sterowanie animacją broni (poniżej) |
| 28 | `i32 parity` — zmiana oznacza ponowny start tej samej sekwencji |
| 32 | `f32 pos[3]`, `f32 rot[3]` (pitch, yaw, roll) |
| 56 | `u32 weapon` — FNV-1a modelu broni dla widoku lub modelu świata aktywnej broni NPC, 0 przy braku danych lub dla ciała gracza, `u32 combo` tylko dla ciała gracza, inaczej 0 |

Brak AN01 lub nieznana sekwencja: UE zostaje przy dotychczasowej ścieżce. RB01/AR03 bez zmian.

Nadajnik jest wkompilowany tylko przy `RB_ANIM=1` (domyślnie wyłączony do czasu integracji w UE).
`./ashen l00` buduje i podmienia wtyczkę automatycznie, potem przywraca poprzednią.

## Rozszerzenie AN01: warstwy i parametry pozy (31.12.2026, w budowie)

Po rekordach (bez zmian) datagram może mieć bloki, zawsze w tej kolejności; brak bloku = brak danych.
Odbiornik przyjmuje też stary datagram bez bloków, odrzuca zły rozmiar lub liczbę.

- `char[4] "AL01"`, `u32 count` (0–128), potem `count` × 32 B: `i32 id`, `i32 serial` (jak w rekordzie),
  `i32 sequence`, `i32 order`, `f32 cycle`, `f32 weight` (0–1), `f32 rate`, `u32 flags`
  (1 = cycle wiarygodny, 2 = zapętlona, 4 = zakończona). Tylko warstwy aktywne o wadze > 0,
  rosnąco według `order` w obrębie encji.
- `char[4] "AP01"`, `u32 count` (0–32), potem `count` × 104 B: `i32 id`, `i32 serial`,
  `f32 param[24]` (`m_flPoseParameter`, znormalizowane 0–1 jak w Source).

- Opcjonalny ostatni blok `char[4] "RG01"`, `u32 count` (1–4). Dla każdego obiektu
  kolejno nagłówek 24 B i bezpośrednio po nim jego kości. Nie ma wypełnienia.
  - Nagłówek `<iiIiiI` zawiera `i32 id, serial` encji prop_ragdoll, `u32 model` (FNV-1a jak AN01),
    `i32 npcId, npcSerial` oraz `u32 boneCount` (1–32). Para NPC jest równa (0,0), gdy
    m_hUnragdoll nie wskazuje na istniejący npc_* z pasującym uchwytem.
  - Każda z boneCount kości zajmuje 28 B (`<i6f`). Pola to `i32 bone` (indeks MDL, 0–255),
    `f32 pos[3]` i `f32 rot[3]` (pitch, yaw, roll w stopniach), w świecie Source.
    Tylko kości fizyczne. Nie zakładaj ciągłości ich indeksów.

AL01 i AP01 używają par id/serial z AN01 dla widoku, gracza i NPC. RG01 jest niezależny od listy AN01.
Bridge uwzględnia do czterech obiektów na próbkę. Oprócz prop_ragdoll odczytuje
prop_ragdoll_attached i prop_ragdoll_puppet. Dla raggib pojedynczy wpis 0 oznacza
sztywną transformację obiektu, przybliżenie korzenia bez tablic fizycznych.
Części mają własne id/serial, hash i indeksy MDL. Nie łącz ich po samym NPC.
Przez pierwsze 5 s od obserwacji pary id/serial ciało ma priorytet bez odcięcia
odległością. Później obowiązuje promień 950 jednostek i histereza 10%.
Co czwartą próbkę ostatnie miejsce dostaje najdłużej pomijany kandydat.
Niepoprawne i powtórzone kości są pomijane. Wymagana jest co najmniej jedna poprawna kość.
Maksymalny rozmiar datagramu bez RG01 wynosi 9504 B, z RG01 wynosi 13192 B.
Samo wystąpienie RG01 nie oznacza śmierci. Flaga 4 AN01 pochodzi z m_lifeState (1 lub 2).
Push, StandUp i FallInRagdoll nie ustawiają jej na podstawie nazwy animacji.
Po usunięciu NPC jego rekord może zniknąć, a ragdoll pozostać bez powiązania.
Nie przypisuj wtedy NPC po samym numerze edyktu.

Dla L00 hash `7f2d5e96` wskazuje na `models/NPC/Phenrig/NPC_Phenrig.mdl`.
BSP nie przypisuje broni Phenrigowi ani `models/NPC/Undead/Npc_undead.mdl`.
Obaj strażnicy używają `models/npc/Necroguard/npc_necroguard.mdl` i weapon_arx_short_sword
(`models/Items/Weapons/Sword_Short/Sword_Short.mdl`). Łucznik ma też weapon_arxcrossbow
(`models/Items/Weapons/Bow_classic/Bow_classic.mdl`) i `models/items/weapons/Quiver_guard/quiver_guard.mdl`.
To wyposażenie mapy. O aktywnej broni rozstrzyga pole weapon w bieżącym rekordzie.

Fakty z `server.dll` gry: DPT_DataTable = 6; `viewmodel` dziedziczy po CBaseCombatCharacter, więc ma
`m_AnimOverlay` (0xf78); `m_flPoseParameter` 24 × f32 (0xec8). Ręce, wszystkie ciosy, bloki i kopnięcia
gracza to sekwencje `layer_*` nakładane na chód/bieg.

`first_basic.mdl` to same ręce (4 sekcje, bez nóg). Ciało bohatera to encja gracza (id 1, zwykle
`models/npc/player/player_basic.mdl`): dostaje zwykły rekord z flagą **16 = ciało gracza** i własne
warstwy/parametry. UE do czasu wdrożenia ciała pomija rekordy z flagą 16.

### Animacja kończąca i części ciała

Od 31.12.2026 w rekordzie ciała gracza (flaga 16) dawne pole reserved pod +60
zawiera m_vAngleCombo (+0x1f60, server 2242632b, client 241f6d14).
Bity 0–11 i 12–23 to odpowiednio X i Y modulo 360°, krok 360/4096°.
Bity 24–31 to Z z zakresu 0–1 pomnożone przez 255. Zero oznacza brak danych
lub zerowy wektor. Flaga 64 oznacza dostępny m_bControlAnimation aktywnej broni,
32 jego wartość (224e0f3b, 224e0300). Stary czytnik ignoruje te bity i pole.
Nie traktuj samego wektora lub flagi jako rozpoznania zabójstwa.
Warstwy widoku i NPC są w AL01 tej samej próbki. Po przejściu w fizykę pozycje
pochodzą z RG01. Nie ma gwarancji osobnej sekwencji ofiary dla każdego ciosu.

W L00 pliki PHY nieumarłego mają 15 brył w całości, 7+8 w wariancie halfcuted
i 14+1 w nohead. Strażnik ma 15, nohead 14+1, noleftarm 12+3, norightarm
i obie nogi 13+2. Druga liczba dotyczy modelu z sufiksem _link.
Indeksy kości wariantów różnią się od bazowych. Ragdoll separation flags
(22372160–223722b5, 241e3a07) opisuje korektę fizyki i nie rozpoznaje odcięcia.

### AF01 — strzały poza dłonią (31.12.2026, `RB_ARROWS=0` wyłącza)

Osobny datagram na port 28021, tylko gdy jest choć jedna wolna strzała, i 4 puste po ostatniej. Nagłówek jak AN01
(magic `AF01`, `q`, `ms`, liczba 0–32), rekord 52 bajty: `i32` encja i serial, `u32` typ (`m_eArrowType`)
i flagi (`m_iArrowFlag`, bit 1 = utkwiła), pozycja, kąty, prędkość (`f32` × 9, jednostki Source). Źródło: encje
`arrowshot` ze stanem 2 (`Docs/Oryginal/kod-3-walka.md` §13). Nie trafia do `an01.bin`.

UE (`AshenArrows.h`) prowadzi strzałę do najnowszej próbki z jej prędkością i nigdy dalej. Strzała w dłoni
i na cięciwie oraz wygięcie łuku wynikają z fazy warstw, więc działają też w starych nagraniach. Łuk gracza wisi
na `LeftHand_Bow`; `RB_BOW=0` przywraca poprzedni sposób. Dane: `Tools/rig_export.py --bow-only`.

### Lokalny zapis i odtwarzanie

Przy RB_MANUAL_L00=1 i ustawionym RB_CAPTURE wtyczka tworzy w katalogu sesji
hosta an01.bin. Plik zawiera powtarzane `u32 liczba_bajtów` little endian
i surowy datagram PS01 albo AN01 (w tym RG01). Limit 256 MiB, bufor 128 KiB,
zapis partiami co około 250 ms lub po wypełnieniu bufora. Awaria może urwać
końcówkę. Odtwarzanie lokalne bez gry Source przez
`python3 Bridge/an01_replay.py "$RB_HOST/runs/<id>/an01.bin" --first 12000 --last 12350`.
Zakres q jest opcjonalny. Porty 28021 i 28022, tempo według ms w nagłówkach.
Nagranie nie zastępuje RB01/AR04 ani wejścia. Pełny widok UE może wymagać
równoległego odtworzenia kanału kampanii.

## PS01 — gracz i walka, UDP 127.0.0.1:28022

Wtyczka wysyła PS01 tuż przed odpowiadającym RB01/RB1A, w obu wariantach RB_ANIM.
Format RB01, AR04 i AN01 pozostaje bez zmian. Odbiornik łączy wyłącznie zgodne
`q, ms, serial gracza`. Nie czeka na brakujący datagram i nie przenosi stanu między próbkami.

Nagłówek i dane gracza mają 88 B, little endian `<4sIIiIii6f8fI`.

| Bajt | Dane |
|---:|---|
| 0 | PS01, u32 q, u32 ms, i32 serial encji 1 |
| 16 | u32 flags, i32 command_number, i32 tick_count ostatniego zapisanego CUserCmd |
| 28 | 3 × f32 pozycja oka XYZ, 3 × f32 pitch, yaw, roll w stopniach Source |
| 52 | cztery pary f32 bieżąca/maksymalna dla życia, many, wytrzymałości i adrenaliny |
| 84 | u32 hpFlags, jak w HP01 |

Bity flags mają wartości 1 (oko dostępne), 2 (odłączony lub nieustalony widok), 4 (para polecenia dostępna),
8 (znany stan parowania), 16 (parowanie), 32 (przełamane parowanie), 64 (znana adrenalina).
Stan parowania pochodzi z m_eParry +0x1c78 (2240610c, 2241db23). Nie potwierdza zderzenia broni.

Oko to pozycja gracza plus m_vecViewOffset +0x774 (223d3b88) i pl.v_angle +0x1f88
(2241a12a, 22455ac3). To widok serwera bez gwarancji zgodności z końcowym obrazem klienta,
zwłaszcza po drganiach, odrzucie i zmianach kamery w scenach. Obcy m_hViewEntity +0x26d0
(22407a82), śmierć lub brak wiarygodnej próbki wyłączają bit 1. W tych przypadkach oraz podczas
filmów i znanych scen z osobną kamerą zachowaj dotychczasową obsługę getpos/FilmProbe.
Porównuj równoległy getpos z okiem PS01 razem z wiekiem linii. Nie nadpisuj czasu getpos.

Po wykonaniu poleceń silnik kopiuje najnowsze do +0x259c (22430248–2243028c, 2242fd10).
Pola +0x25a0 i +0x25a4 dekoduje 2245e9b1/2245ea07. Przy odtwarzaniu brakującej komendy
silnik może zwiększyć sam tick (224301e0). Numer polecenia identyfikuje próbkę wejścia Source.
Nie daje ścisłego potwierdzenia konkretnego IN01/XTest. Przy pauzie może się powtarzać.

Opcjonalny blok NP01 po 88 B ma nagłówek `<4sI` i 1–32 rekordy `<ii3fI` po 24 B.
Każdy zawiera id, serial, życie NPC, m_flLastDamageTime, m_flLastPlayerDamageTime
(czas symulacji w sekundach) oraz m_bBlockLayer (0/1). Dotyczy Phenriga, nieumarłych i obu
typów strażników L00. CAI_BaseNPC zapisuje czasy +0x1c98/+0x1c9c (2229cbd2, 2229cc00).
Warstwa bloku CMM_NPC_BaseBiped +0x3af4 (222aa76c, 222a9371) może być zapobiegawcza.
Pierwsza próbka po zmianie generacji, id/serial lub cofnięciu czasu stanowi punkt odniesienia.
Wzrost znacznika obrażeń od gracza wskazuje zarejestrowane obrażenia, bez liczby trafień,
dokładnej kwoty i miejsca kontaktu. Zmiana życia gracza również nie wskazuje sprawcy.
m_lastDamageAmount gracza zapisuje się przed zatwierdzeniem obrażeń (2240f867–2240f87a).
Brak potwierdzonego kontaktu bloków oraz pozycji, normalnej i materiału trafienia w ścianę.
Nie generuj Block ani Impact z samej postawy, czasu lub spadku życia.

### AC01 — stan akcji gracza (31.12.2026, `RB_ACTION=0` wyłącza)

Ostatni blok PS01, po opcjonalnym NP01, 20 B `<4s4i>`: `AC01`, `m_PlayerCombatMove` (+0x20f8),
`m_PlayerCombatMoveParallel` (+0x2100), `m_iNumMoulinet` (+0x2108), `m_iActiveLayer` (+0x2110, −1 = brak).
Brak bloku oznacza starszą wtyczkę lub nagranie. Nazwy stanów: `Docs/Oryginal/tabele/kod-enumy.json`.

UE nie odbiera PS01, więc te same dane tej samej próbki są też w AN01, w polach dotąd zerowych:
- rekord modelu widoku (flaga 1), +60: bit 31 = dane są, bity 0–9 stan, 10–19 stan równoległy, 20–23 licznik combo;
- AL01 modelu widoku, `flags`: 8 = warstwa `m_iActiveLayer`, 16 = znane miejsce w `m_AnimOverlay`, bity 8–15 = to miejsce.

UE używa ich do rozpoznania warstwy przy powtórzonym ciosie, udziału pitch rąk i zwolnienia w finisherze.
Bez nich dobiera po nazwach, jak dotąd.

Wagi AL01 to gotowy wynik serwera: nowa warstwa narasta przez 1/15 s, stara trwa jeszcze 0,2 s i gaśnie
przez 0,3 s (22435260: `0.3, 0.2`). Zmieniają się co drugą próbkę, więc UE prowadzi je między próbkami
(`RB_SWING_SMOOTH=0` wyłącza). Nie dodawaj własnego wygaszania 0,2–0,3 s, bo warstwa gasłaby dwa razy.

### FW01 i FL01: mimika (31.12.2026, `RB_FACE=0` wyłącza po obu stronach)

FW01 (`Bridge/face.h` → `AshenFace.h`, UDP 127.0.0.1:28031) to osobny datagram po AN01 tej samej próbki.
Nagłówek 16 B: `FW01`, q, ms, liczba 1–8. Rekord 176 B `<iiIf3fHH72h>` (drugie `H` to dwa bajty odchyleń, niżej): id, serial, hash modelu jak w AN01,
czas klienta, punkt patrzenia (`m_viewtarget` klienta +0x1958), liczba wag, odchylenia `eyes_updown` i `eyes_rightleft`
(dwa bajty ze znakiem, ćwierci stopnia, z `m_flexWeight` klienta +0x1994; 0 = brak),
wagi × 8192 z nasyceniem. Idzie 8 najbliższych żywych i widocznych postaci z kształtami twarzy.
Bez takiej postaci nie ma żadnego odczytu ani pakietu.

Wagi pochodzą z tablicy klienta pod wskaźnikiem +0x1ca0 (`SetupWeights`, client.dll 2402c760): wynik po
regułach, wygładzony `D = k·D + (1−k)·W`, `k = 0,8^(dt/0,033)`. UE odzyskuje `W` z dwóch próbek i różnicy
czasu klienta (gpGlobals `client+0x3c9c58`, +0xc). Adresy są ważne tylko dla wersji sprawdzanej przez `HandLog`.
W żywej grze niesprawdzone: czy wagi liczą się raz na klatkę i czy czas pasuje do narysowanej klatki.

`face.bin` obok `an01.bin`: wiersz `<4sIIIfifffIIIIi>` 56 B (`FC01`, rozmiar, q, ms, czas rzeczywisty, numer klatki,
rzeczywisty czas klatki, czas klienta, czas klatki, liczba rekordów, liczba postaci z mimiką, przyczyna ostatniego
nieudanego odczytu, serial w kliencie, serial w AN01) i do 3 rekordów FW01. Przyczyny: 1 brak encji, 2 inny serial,
3 brak tablicy lub punktu patrzenia, 4 wartość spoza zakresu. Limit 64 MB.

FL01 to `Private/<mapa>Rig/<model>.flex` z `Tools/flex_export.py` (`.look.flex` dla siatki z `L00RigLook`).
Nagłówek 28 B: `FL01`, wersja 2 (UE czyta też 1, wtedy bez tęczówek), wierzchołki `.rig`, wagi, kształty, wiersze, oczy. Kształt `<2I4f2I>`: waga prawa
i lewa, cztery progi, pierwszy wiersz, liczba. Wiersz `<HBB6e>`: wierzchołek, speed, side, przesunięcie, zmiana
normalnej. Oko `<i3ff3f3ff6i6f2iifi>`; ostatnie trzy pola to sekcja gałki, zoffset i flagi (1 = `$nolight`).
Bez pliku lub pakietu twarz jest nieruchoma.

### Oczy i wzrok (1.01.2027, `RB_EYES=0` wyłącza w UE)

`flex_export.py` zapisuje obok `.flex` obrazy `<model>.eye<k>.png` (gałka) i `<model>.iris<k>.png` (tęczówka z alfą).
Materiał `/Game/AshenEyes/M_AshenEye` robi `Tools/eyes.sh`; UE tworzy z niego instancję na postać i oko.
Bez materiału, obrazów lub wersji 2 zostają stare gałki.

Wzrok (client.dll 2402a5d0): cel w układzie punktu `eyes`, nie bliżej niż 4 jednostki, plus odchylenia, najwyżej 30°
od osi głowy. Bez FW01, po sekundzie ciszy albo przy celu (0,0,0) oczy patrzą na wprost głowy.
Tęczówka (studiorender.dll 2c0311f0): dwie płaszczyzny ze skalą `iris_scale` i przesunięciem 2 × zoffset.
Powieki idą za wzrokiem: `r·(sin A·(up_oka·up) + cos A·(przód_oka·up))`. Błysk w oryginale silnik rysuje ze świateł
(2c031b90), a nie z `$glint`; w UE daje go połysk materiału. Ghul i cyklop mają `$nolight`: oczy nie zależą od światła.
Nekrogwardia i zombie mają oczy namalowane na teksturze ciała, jak w oryginale.

### Opcjonalny sufiks HP01

`state.hp_suffix()` zwraca 32 B `<4sffffffI` w kolejności HP01, życie, max życia, mana,
max many, wytrzymałość, max wytrzymałości, hpFlags. Bity 1/2/4 oznaczają znane pary,
8 oznacza m_lifeState 1 lub 2. Nieznane pary mają dwa zera. Pola gracza pochodzą z SendTable
22425c0f–22425e1d. Adrenalina pozostaje w PS01. Włącz HP01 wyłącznie dla zgodnego UE.
Jeśli występuje LK01, HP01 umieść bezpośrednio przed nim. Odbiornik zdejmuje najpierw LK01,
potem HP01, następnie dekoduje dotychczasowy pakiet.
