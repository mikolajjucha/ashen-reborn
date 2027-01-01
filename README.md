# Dark Messiah of Might and Magic — Ashen Reborn

**An unofficial, work-in-progress mod that draws Arkane's 2006 classic in Unreal Engine 5, while the original game keeps running underneath.**

`0.3.0-beta.1` · Linux · Unreal Engine 5.9 · Source

[English](#how-it-works) · [Po polsku](#po-polsku)

![The road into the city in the first chapter, drawn in Unreal Engine 5](Docs/images/road.jpg)

> [!IMPORTANT]
> This repository contains **code only**. There are no models, textures, sounds, maps or executables from the game, only a few screenshots. You need your own legally purchased copy of Dark Messiah of Might and Magic; everything is converted from it locally on your computer.

## How it works

This is not a remake of the gameplay. The original game runs hidden in the background and still decides everything: physics, combat, enemies, quests and saves. Unreal Engine 5 only shows the picture and reads your keyboard and mouse.

```mermaid
flowchart LR
    I[Keyboard and mouse] --> UE[Unreal Engine 5<br/>picture, menu, HUD]
    UE -- input --> S[Original game<br/>simulation, sound, saves]
    S --> B[Bridge plugin<br/>camera, animation, entities]
    B -- local UDP --> UE
```

The goal is the look of the original with softer shapes, better light and more detail, not a different art style.

## Screenshots

Captured in Unreal Engine 5. The courtyard is from a real play session, the others are test scenes.

| | |
|---|---|
| ![City on fire, one of the late chapters](Docs/images/burning.jpg) | ![Hall with a fireplace in the second chapter](Docs/images/hall.jpg) |
| ![Rainy night in the third chapter](Docs/images/night.jpg) | ![Guard in front of the city gate](Docs/images/gate.jpg) |
| ![The wizard by the fireplace](Docs/images/wizard.jpg) | ![The arena in the prologue](Docs/images/arena.jpg) |
| ![Underground temple in the eighth chapter](Docs/images/temple.jpg) | ![Cyclops in the courtyard, first chapter, in play](Docs/images/courtyard.jpg) |

## What works

- The prologue (`L00`) and the first chapters (`L01_A` to `L02_B2`) have been played in UE5 without a crash
- All 32 campaign maps are converted and can be drawn in UE5; the later ones have only been checked in still pictures
- Live camera, movement, combat, bow, finishers, severed limbs, dropped weapons and bodies that stay
- Hero, enemies and city guards animated with the game's own skeletons and animation state, including faces and eyes
- Barrels, crates and planks that break into their original parts, and sword marks on stone, wood and metal
- Inventory, skills, spells, Dark Vision, item bar, use prompts and notices in UE5
- Main menu, films, loading screens, difficulty choice, settings, saving and loading
- Optional Polish language for menus, items, goals and captions. The voices stay in English, and the texts themselves are not in this repository

## New in 0.3

- **Light:** new art direction on every map, with sun, fire, sky and haze matched to each place
- **Shape:** walls, roofs, windows and arches with real relief instead of flat pictures
- **Ground:** modelled cobbles and earth in the first chapter, and a new bone floor in the prologue
- **Nature:** new trees, grass, plants, ivy and boulders
- **Air:** light shafts, low fog, softer smoke and dust
- **Maps:** conversion tools for the whole campaign instead of two maps
- **Sound:** first step towards playing the original sounds in UE5 (off by default, `RB_UE_SOUND=1`)
- **Loading and smoothness:** shorter loading and tools that measure stalls

## In progress

- Short stalls that come from the hidden original game, most visible in the first chapter
- Moving the sound, and later the physics, from the original game to UE5
- Checking the later chapters in real play

This is a beta. Expect missing effects, visual glitches and a long first start. The full plan is in the [roadmap](Docs/ROADMAP.md) (Polish).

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

**Nieoficjalny mod w trakcie tworzenia. Rysuje klasyka Arkane z 2006 roku w Unreal Engine 5, a oryginalna gra działa pod spodem.**

To nie jest przepisana gra. Oryginał działa ukryty w tle i nadal odpowiada za fizykę, walkę, przeciwników, zadania i zapisy. Unreal Engine 5 pokazuje obraz i odbiera klawiaturę oraz mysz. Styl ma zostać taki jak w oryginale, tylko z łagodniejszymi kształtami, lepszym światłem i większą liczbą szczegółów.

W wersji 0.3 prolog (`L00`) i pierwsze rozdziały (`L01_A` do `L02_B2`) zostały przegrane w UE5 bez awarii. Wszystkie 32 mapy kampanii są przetworzone i można je wyświetlić, ale dalsze sprawdzono na razie tylko na nieruchomych kadrach. Nowości to między innymi oświetlenie dobrane do miejsc na każdej mapie, wypukłe mury, dachy i okna, modelowany bruk w pierwszym rozdziale, nowe drzewa, trawa i głazy, snopy światła i mgła przy ziemi oraz opcjonalny język polski (głosy zostają po angielsku, a teksty nie są częścią repozytorium). Największy znany problem to krótkie przycięcia, które powoduje działająca w tle oryginalna gra.

**W repozytorium jest wyłącznie kod.** Nie ma tu żadnych plików z gry, jest tylko kilka zrzutów. Potrzebujesz własnej, legalnie kupionej kopii, z której wszystko jest przetwarzane lokalnie na Twoim komputerze.

Kod jest na licencji MIT. Możesz zrobić forka i zaproponować zmiany przez pull request; do `main` włącza je tylko właściciel.

[Instrukcja i polecenia](Docs/INSTRUKCJA.md) · [Plan](Docs/ROADMAP.md) · [Stan prac](Docs/STATUS.md)

---

## Contributing

Fork the repository and open a pull request. Direct changes to `main` are closed; only the owner merges. Please never include files from the game.

## License

The code is released under the [MIT License](LICENSE). The license does not cover the game itself or its artwork visible in the screenshots.

## Legal

Ashen Reborn is a non-commercial fan project. It is not affiliated with or endorsed by Ubisoft, Arkane Studios, Valve or Epic Games. Dark Messiah of Might and Magic and all related names and assets belong to their respective owners.
