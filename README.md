# Dark Messiah of Might and Magic — The Second Coming

**An unofficial fan remake in Unreal Engine 5, still in progress. It redraws the 2006 classic by Arkane and takes over the game itself, part by part.**

`0.4.0-beta.1` · Linux · Unreal Engine 5.9 · Source

[English](#how-it-works) · [Po polsku](#po-polsku)

![New cliffs next to the first house on the road to the city, drawn in Unreal Engine 5](Docs/images/cliff.jpg)

> [!IMPORTANT]
> This repository contains **code only**. There are no models, textures, sounds, maps or executables from the game, only a few screenshots. You need your own legally purchased copy of Dark Messiah of Might and Magic; everything is converted from it locally on your computer.

## How it works

The original game still runs hidden in the background and decides combat, enemies, quests and saves. Unreal Engine 5 draws the picture, reads your keyboard and mouse, and now also computes the first parts of the game. The plan is to move the rest over step by step, until the hidden original is no longer needed.

```mermaid
flowchart LR
    I[Keyboard and mouse] --> UE[Unreal Engine 5<br/>picture, menu, HUD,<br/>debris]
    UE -- input --> S[Original game<br/>simulation, sound, saves]
    S --> B[Bridge plugin<br/>camera, animation, entities]
    B -- local UDP --> UE
```

The goal is the look of the original with softer shapes, better light and more detail, not a different art style.

## Screenshots

Captured in Unreal Engine 5. The skills screen is from a live game with the Polish texts on, the others are test scenes.

| | |
|---|---|
| ![Burning street in the first chapter](Docs/images/street.jpg) | ![Autumn courtyard in the second chapter](Docs/images/courtyard.jpg) |
| ![Fire in the streets at night](Docs/images/campfire.jpg) | ![Rainy night in the third chapter](Docs/images/night.jpg) |
| ![Cyclops in the city](Docs/images/cyclops.jpg) | ![The wizard by the fireplace](Docs/images/wizard.jpg) |
| ![Ship off the coast in the ninth chapter](Docs/images/shore.jpg) | ![City on fire, one of the late chapters](Docs/images/burning.jpg) |
| ![The road into the city](Docs/images/road.jpg) | ![Inventory and skills screen drawn in Unreal Engine 5](Docs/images/inventory.jpg) |

## What works

- The prologue (`L00`) and the first chapters (`L01_A` to `L02_B2`) have been played in UE5 without a crash
- All 32 campaign maps are converted and can be drawn in UE5; the later ones have only been checked in still pictures
- Live camera, movement, combat, bow, finishers, severed limbs, dropped weapons and bodies that stay
- Hero, enemies and city guards animated with the game's own skeletons and animation state, including faces and eyes
- Barrels, crates and planks that break into their original parts, and sword marks on stone, wood and metal
- Inventory, skills, spells, Dark Vision, item bar, use prompts and notices in UE5
- Main menu, films, loading screens, difficulty choice, settings, saving and loading
- Optional Polish language for menus, items, goals and captions. The voices stay in English, and the texts themselves are not in this repository

## New in 0.4

- **New name:** Ashen Reborn is now The Second Coming
- **Inventory and skills:** the character screen is drawn in UE5 and sends its commands to the original game. Buying skills, using items and arranging them work in a short live test
- **Breaking things:** debris is simulated in UE5, wood floats and metal sinks
- **Bodies:** UE5 finishes the movement after the original game lets go of a body
- **Thrown and pushed objects:** can be simulated in UE5 (off by default, `RB_UE_PROPS=1`)
- **Player movement and map logic:** UE5 can compute them next to the original and compare the results, without taking over yet (`RB_UE_MOVE=1`, `RB_UE_LOGIC=1`)
- **Scenes:** characters no longer cut through the camera in tests on recorded scenes, better light in the opening scene, softer Dark Vision
- **Cliffs:** new rock shapes in the first chapter

Most of the rest has been checked on recordings and in test scenes, not yet in a full playthrough.

## In progress

- Short stalls that come from the hidden original game, most visible in the first chapter
- Turning on sound and objects in UE5 by default, then player movement, doors and gates
- Rounder and chipped edges on walls
- Checking the later chapters in real play

This is a beta. Expect missing effects, visual glitches and a long first start. The full plan, version by version, is in the [roadmap](Docs/ROADMAP.md) (Polish).

## Requirements

- Linux with Gamescope, Xwayland, libX11 and libXtst
- Unreal Engine 5.9 built for Linux
- Clang and LLD, to build the Bridge plugin
- Python 3 with NumPy and Pillow, and FFmpeg for the intro films
- Your own copy of the game. Work on a **separate copy**, never on the Steam installation
- Developed on an RTX 4080; other hardware has not been tested

There is no installer yet. Setting the project up needs local paths and an asset conversion step, so for now it is mainly for people who are comfortable with code. Commands are listed in the [manual](Docs/INSTRUKCJA.md) (Polish).

## Repository layout

| Folder | Contents |
|---|---|
| `Bridge/` | Source plugin, input, launcher and the local network link |
| `Unreal/` | UE5 project and the C++ renderer |
| `Tools/` | Converters that read your own game files |
| `Tests/` | CPU and synthetic checks |
| `Docs/` | Status, roadmap and animation notes (Polish) |

---

## Po polsku

**Nieoficjalny mod w trakcie tworzenia. Rysuje klasyka Arkane z 2006 roku w Unreal Engine 5 i krok po kroku przenosi tam samą grę.**

Oryginał nadal działa ukryty w tle i odpowiada za walkę, przeciwników, zadania i zapisy. Unreal Engine 5 pokazuje obraz, odbiera klawiaturę i mysz, a od wersji 0.4 liczy też pierwsze części gry. Docelowo ukryty oryginał ma przestać być potrzebny. Styl ma zostać taki jak w oryginale, tylko z łagodniejszymi kształtami, lepszym światłem i większą liczbą szczegółów.

Prolog (`L00`) i pierwsze rozdziały (`L01_A` do `L02_B2`) zostały przegrane w UE5 bez awarii. Wszystkie 32 mapy kampanii są przetworzone i można je wyświetlić, ale dalsze sprawdzono na razie tylko na nieruchomych kadrach. Nowości w 0.4 to ekran ekwipunku i umiejętności rysowany w UE, odłamki liczone w UE (drewno pływa, metal tonie), nowe klify w pierwszym rozdziale oraz ruch gracza i logika map liczone na próbę obok oryginału. Ekran ekwipunku przeszedł krótką próbę w grze, a większość reszty sprawdzono na nagraniach i scenach testowych, jeszcze nie w pełnej grze. Język polski jest opcjonalny: głosy zostają po angielsku, a teksty nie są częścią repozytorium. Największy znany problem to krótkie przycięcia, które powoduje działająca w tle oryginalna gra.

**W repozytorium jest wyłącznie kod.** Nie ma tu żadnych plików z gry, jest tylko kilka zrzutów. Potrzebujesz własnej, legalnie kupionej kopii, z której wszystko jest przetwarzane lokalnie na Twoim komputerze.

Kod jest na licencji MIT. Możesz zrobić forka i zaproponować zmiany przez pull request; do `main` włącza je tylko właściciel.

[Instrukcja i polecenia](Docs/INSTRUKCJA.md) · [Plan](Docs/ROADMAP.md) · [Stan prac](Docs/STATUS.md)

---

## Contributing

Fork the repository and open a pull request. Direct changes to `main` are closed; only the owner merges. Please never include files from the game.

## License

The code is released under the [MIT License](LICENSE). The license does not cover the game itself or its artwork visible in the screenshots.

## Legal

The Second Coming (formerly Ashen Reborn) is a non-commercial fan project. It is not affiliated with or endorsed by Ubisoft, Arkane Studios, Valve or Epic Games. Dark Messiah of Might and Magic and all related names and assets belong to their respective owners.
