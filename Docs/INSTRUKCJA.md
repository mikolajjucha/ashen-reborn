# Instrukcja i polecenia (0.4.0-beta.1)

Lokalny prototyp graficzny dla prologu L00 gry Dark Messiah. Za symulację odpowiada Source. Obraz powstaje w Unreal Engine 5.9.0 na Linuksie. Wersja robocza zawiera działającą powtórkę z perspektywy gracza oraz test połączenia z grą na arenie.


## Gra w L00

Najprościej ręcznie od samego początku: `./ashen l00`. To zwykły start `campaign new` bez bota, wymuszonych limitów i odziedziczonych przełączników testowych. Na starcie i przy wyjściu terminal pokazuje identyfikator `play_...` i katalog `Runs/<id>/`; UE zapisuje tam `marks.jsonl` i `mark-001.png` itd., a Bridge — `l00.jsonl` i `l00-hint.txt`. F7 robi znacznik i zrzut UE, P pauzuje, F9 restartuje całe L00, Esc kończy sesję. Pierwsze wczytywanie może potrwać.

Z uruchomionym Steam i zamkniętym Dark Messiah wykonaj `./ashen play`. Kliknij okno UE5, kiedy wczyta się arena z zapisu `r96guards`. Ładowanie może potrwać kilkadziesiąt sekund. Tryb wymaga Gamescope, Xwayland, libX11 i libXtst. Ukryty proces kopii RB_HOST wykonuje symulację i odtwarza dźwięk. Zamknięcie okna kończy sesję.

- WASD i mysz sterują ruchem i widokiem. Strzałki również obracają kamerę.
- Spacja skacze, Shift włącza sprint, Ctrl kucanie, E użycie, F kopnięcie. Lewy i prawy przycisk myszy odpowiadają za atak i blok.
- P wysyła pauzę, F9 wczytuje ponownie wybrany zapis, Esc lub F10 kończy sesję.

Polecenie `./ashen saves` sprawdza mapy lokalnych zapisów. Poza areną można uruchomić eksperymentalne punkty `./ashen play r96upper`, `./ashen play r96end` i scenę filmową `./ashen play r96film`. Zapis `r96chapter` wymaga L01_A; blokada dotyczy tylko `./ashen play`. Kampanie: `./ashen campaign new` (F9 restartuje L00), `./ashen campaign r96film`, `./ashen campaign r96chapter` oraz `./ashen campaign autosave` (tylko gdy aktualny zapis w kopii to L01_A; zapis rotuje).

UE5 wyświetla menu, HUD, ekwipunek, pasek przedmiotów, podpowiedzi użycia i stan wczytywania (`RB_HUD=0` i `RB_UI=0` wyłączają HUD i ekwipunek). Ręce, ciało i przeciwnicy korzystają z animacji Source (`RB_ANIM=0` wyłącza).

### Przełączniki

| Ustawienie przed `./ashen l00` | Działanie |
|---|---|
| `RB_DRAMA=0` | Poprzednie oświetlenie. |
| `RB_NEW_GROUND=0` | Poprzednia ziemia i bruk. |
| `RB_LANG=en` | Teksty gry po angielsku. Polskie wymagają własnych plików w `Private/Polski` (`Tools/polski/buduj.py`). |
| `RB_CALLS=0` | Bez napisów okrzyków. |
| `RB_UE_SOUND=1` | Próbne odtwarzanie dźwięków gry w UE5. |
| `RB_UE_PROPS=1` | Próbne liczenie rzucanych i pchanych przedmiotów w UE5. |
| `RB_UE_MOVE=1` | UE5 liczy ruch gracza obok oryginału i porównuje wyniki. Niczego nie przejmuje. |
| `RB_UE_LOGIC=1` | To samo dla drzwi, mechanizmów i skryptów map. Wynik w `logic.txt` przebiegu. |
| `RB_UI_SHEET=0` | Poprzedni ekran ekwipunku. |
| `RB_SCANS=0` | Poprzednie klify w `L01_A`. |

## Otwieranie projektu

W terminalu, w głównym katalogu projektu, wykonaj kolejno

```bash
./ashen check
./ashen replay
```

Pierwsza komenda sprawdza dane bez uruchamiania GPU. Druga otwiera okno UE5 i zapętla zapis ruchu. Zamknięcie okna kończy pokaz. Powtórka działa bez Steam. Obraz jest generowany na żywo ze zlokalizowanych na tym komputerze zasobów. Do ręcznego sterowania służy osobne polecenie `./ashen play`.

## Polecenia

| Polecenie | Zastosowanie |
|---|---|
| `./ashen play-game` | Menu i pełne uruchomienie: nowa gra z wyborem trudności, wczytywanie, ustawienia. |
| `./ashen l00` | Ręczna gra od początku L00 (jak `campaign new`, bez bota i limitów). Pokazuje `play_...` i `Runs/<id>/`; F7 znacznik/zrzut, P pauza, F9 restart L00, Esc wyjście. |
| `./ashen l00-materials` i `./ashen l00-entities` | Od nowa budują tekstury i ruchome obiekty L00. |
| `./ashen play` | Ręczne sterowanie z okna UE5 na arenie, bez automatycznego scenariusza i limitu czasu testu. |
| `./ashen playcheck` | Test sterowania na dwóch wirtualnych ekranach Gamescope. Wymaga Steam i zamkniętej gry. Sprawdza atak, blok, kopnięcie, ruch, pauzę, wznowienie, F9 i obiekty na arenie. Z nazwą zapisu, np. `./ashen playcheck r96upper`, sprawdza pauzę i powrót do tego punktu. |
| `./ashen test` | Jeden przebieg powtórki na wirtualnym ekranie Gamescope. Wyniki w Runs. |
| `./ashen shots` | 12 zrzutów PNG 1920 × 1080 z UE5. Wariant `./ashen shots 4k` sprawdza te same kadry w 3840 × 2160. |
| `./ashen shots strike` | 25 ujęć ciosu ze stałej kamery. Test bez GPU uruchamia `python3 Tests/strike.py`. |
| `./ashen strikes` | Importuje tylko grupę Strikes. W razie braku GLB lub metadanych generuje je z lokalnej kopii. Po imporcie wykonaj `./ashen packets` i `./ashen check`. |
| `./ashen build` | Kompilacja modułu C++ pod lokalny UnrealEditor dla Linuksa. |
| `./ashen materials` | Po kompilacji zapisuje brakujące flagi Nanite w lokalnych materiałach UE5 bez ponownego importu. Import wykonuje ten krok automatycznie. |
| `./ashen editor` | Edytor projektu i Content Browser. Mapa startowa Entry jest pusta. Scenę składa C++ po uruchomieniu powtórki. |
| `./ashen live 800` | Test z lokalną kopią Source w 800 × 600, zapisem r96guards i automatycznym scenariuszem. Zamknij wcześniej grę. Wariant 1280 używa 1280 × 720. |
| `python3 Tests/feet.py` | Sprawdza kontakt butów strażnika z siatką podłoża w 398 próbkach przed upadkiem. Wymaga NumPy i lokalnych GLB. |
| `python3 Tests/guards.py` | Sprawdza nagłówki AR03 względem osobnego kodera AR02 oraz próbki z 0, 1, 2 i 9 strażnikami, ruchem kamery i atakiem. |
| `python3 Tests/saves.py` i `python3 Tests/relay.py` | Lokalne testy uszkodzonych zapisów i pakietów, niepełnego wpisu F9 i sygnału zmiany mapy. |
| `python3 Tests/npcs.py --self-test` | Lokalny test doboru i identyfikacji NPC. |
| `python3 Tests/guards_live.py` | Test UDP i odbiornika AR03 bez UE, Source i GPU. |
| `python3 Tests/tunnel_live.py` | Syntetyczne kadry tunelu L00: kolejność GT01/PL01/TN01, reset oraz ruch skrzynki. Wymaga UE5 i GPU. |
| `python3 Tests/results.py Runs/verify_…` | Analiza katalogu wyników; przed uruchomieniem wykonaj `source .local.sh` i `export RB_HOST`. |
| `./ashen packets` | Odtwarza pliki scene.json, loop.bin i shots.bin z lokalnego nagrania RB01. |
| `./ashen fittings` | Selektywny import brakującej grupy Fittings z lokalnego GLB. Po pierwszym imporcie wykonaj `./ashen packets` i `./ashen check`. |
| `./ashen convert` i `./ashen import` | Ponowna konwersja i import. Nadpisują dane wygenerowane. Do normalnej pracy wystarczą gotowe lokalne zasoby. |

## Zależności i przenoszenie

Bridge/record.py zapisuje archiwalne próbki jako 64-bajtowy AR02. Automatyczny tryb live `./ashen live` również wysyła AR02 bez sterowania. Tryby `./ashen play` i `./ashen playcheck` wysyłają AR03 na UDP 28019: 68 bajtów nagłówka i liczby rekordów plus 24 bajty na każdego z 0–8 najbliższych `npc_necro_guard`. Rekord zawiera ID i serial, pozycję XYZ oraz indeks pozy. Pierwsze 64 bajty AR03 są zgodne bajtowo z nagłówkiem AR02 poza magic (`AR03` zamiast `AR02`), więc odbiornik zachowuje zgodność dla nagłówka.

Na tej maszynie ścieżki zapisano w ignorowanym przez Git pliku `.local.sh`. UE_ROOT wskazuje katalog z Engine, RB_HOST odizolowaną kopię gry z prefiksem Proton, RB_PBR lokalne materiały, RB_HOME osobny katalog ustawień UE. Zachowaj katalog work poprzedniego projektu. Silnik i środowisko Source znajdują się w nim poza tym repozytorium.

Do kompilacji służy zestaw narzędzi z UE. Do konwersji potrzebne są Python 3, NumPy i Pillow. Test live korzysta z lokalnej instalacji Steam, Proton Experimental, SteamLinuxRuntime_4, Gamescope i nvidia-smi. Oryginalna instalacja gry pozostaje bez zmian.

Git przechowuje kod, konfigurację i dokumentację. Lokalna kopia ma też **Private/**, wygenerowane foldery w **Unreal/Content/** i **Unreal/Binaries/**. Nie publikuj plików gry ani silnika. Nowy klon lub osobny worktree nie zawiera prywatnych danych. W nowym, czystym worktree na tym samym komputerze uruchom `bash Tools/worktree.sh` z katalogu projektu. Kopiuje lokalne zasoby z głównego katalogu przez copy-on-write, jeśli system plików to obsługuje. Na innym komputerze trzeba dodatkowo skonfigurować własne zależności i ścieżki.

## Odbuduj wszystko

Nie ma jednego polecenia. Potrzebne są: `.local.sh`, oznaczona kopia `RB_HOST`, `RB_PBR`, nagranie `Private/frames.bin` (tworzy je tylko przebieg z grą), a dla `l00_prop_tex` i ekranów ładowania także modele spoza repo (`RB_SR_WORK`). Gra ma być zamknięta. Kolejność z katalogu projektu:

```bash
source .local.sh; export RB_HOST RB_PBR
export PYTHONPATH=$PWD/Unreal/Content/Python:$PWD/Tools
./ashen build
mkdir -p Private/assets && ./ashen convert && ./ashen import
# L00: materiały i obiekty
./ashen l00-materials && ./ashen l00-entities
for s in extras fx gibs combat fight; do bash Tools/import_l00_$s.sh; done
for s in chest_props tunnel_props entrance_props gate_props planks undead_npc; do bash Tools/import_$s.sh; done
# wygląd i geometria (kolejność ma znaczenie)
bash Tools/l00_look_mats.sh
bash Tools/l00_prop_tex.sh
bash Tools/l00_refine.sh route
bash Tools/l00_walls.sh
for s in bones break ambient camp far rope ropes water; do bash Tools/l00_$s.sh; done
# efekty: najpierw eksport na CPU, potem import
python3 Tools/l00_blood.py && bash Tools/l00_blood.sh
python3 Tools/l00_smoke.py && bash Tools/l00_smoke.sh
python3 Tools/spell_fx.py && bash Tools/spell_fx.sh
python3 Tools/l00_lights.py
bash Tools/fire_export.sh && bash Tools/sky_export.sh && bash Tools/hud_export.sh
python3 Tools/ui_export.py
RB_BASE=$PWD/Private python3 Tools/loading_screens.py   # --model: patrz nagłówek skryptu
# postacie
(cd Private && python3 ../Tools/rig_export.py && python3 ../Tools/rig_export.py --l01 && python3 ../Tools/rig_look.py)
# L01_A
python3 Tools/chapter.py && python3 Tools/chapter_props.py
./ashen chapter-import && bash Tools/import_chapter_props.sh
python3 Bridge/chapter_scene.py   # loop.bin i shots.bin wymagają --capture z nagraniem L01_A
for s in materials entities ropes water; do bash Tools/l01_$s.sh; done
python3 Tools/l01_smoke.py && bash Tools/l01_smoke.sh
```

`/Game/L00RigLook` nie ma jeszcze skryptu uruchamiającego: `Tools/rig_look.ue.py` trzeba wykonać w edytorze z `RB_BASE` i `RB_PROJECT`. Lista wynika z zależności w skryptach i nie była uruchomiona w całości na czystej kopii.
