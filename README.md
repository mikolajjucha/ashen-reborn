# Dark Messiah of Might and Magic — Ashen Reborn

**An unofficial, work-in-progress mod that draws Arkane's 2006 classic in Unreal Engine 5, while the original game keeps running underneath.**

`0.2.0-beta.1` · Linux · Unreal Engine 5.9 · Source

[English](#how-it-works) · [Po polsku](#po-polsku)

![The arena in the prologue, drawn in Unreal Engine 5](Docs/images/arena.jpg)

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

Development captures from Unreal Engine 5, taken in test scenes.

| | |
|---|---|
| ![Undead and guards by the fire](Docs/images/enemies.jpg) | ![Crypt with cobwebs and a stone relief](Docs/images/crypt.jpg) |
| ![Room lit by a campfire](Docs/images/fire.jpg) | |

## What works

The prologue (map `L00`) is the current focus.

- Playing the prologue with live camera, movement and combat
- Lumen lighting, fog, fire, smoke, water and moving chains
- Hero and enemies animated with the game's own skeletons and animation state
- Finishers, severed limbs and bodies that stay
- Barrels and crates that break into pieces
- Main menu, settings, new game, saving and loading
- The first look at the next map, `L01_A`

## In progress

- Inventory, spells and the item bar in UE5
- Original loading screens in higher resolution
- Rounder walls and corners across the whole prologue
- Real depth in the bone-covered floors
- Spell effects and other missing particles

This is a beta. Expect missing effects, visual glitches and long loading times. The full plan is in the [roadmap](Docs/ROADMAP.md) (Polish).

## Requirements

- Linux with Gamescope, Xwayland, libX11 and libXtst
- Unreal Engine 5.9 built for Linux
- Clang and LLD, to build the Bridge plugin
- Python 3 with NumPy and Pillow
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

Teraz skupiamy się na prologu (mapa `L00`). Działają w nim ruch, walka, animacje bohatera i przeciwników, finishery, niszczenie beczek i skrzyń, światło, woda, ogień oraz menu z zapisami. W przygotowaniu są ekwipunek i czary, oryginalne ekrany ładowania w wyższej rozdzielczości i zaokrąglone ściany.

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
