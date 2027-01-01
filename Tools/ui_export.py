"""Export item, spell and belt art for the in-game UI: python3 Tools/ui_export.py

Reads the archives of the private game copy (RB_HOST) and writes to Private/Hud:
 ui_items.png  icon cells, ui_belt.png  belt background, ui_select.png  frame,
 ui_use.png    corners around the thing E would use and the stealth eye (AshenUse.h),
 ui_items.json model path hash -> cell and Polish name, spell number -> cell.
AshenInventory.h loads them at run time. Without them the belt shows text only.
The output is game data: it stays local and is never published.
"""
import json
import os
import re
from pathlib import Path

host = Path(os.environ["RB_HOST"])
if not (host / ".ashen-l00-sandbox").is_file():
    raise RuntimeError("Missing RB_HOST sandbox marker")
import assets
from codec import decode
from PIL import Image, ImageChops

NAMES = {
    "axe": "Topór", "banana01": "Banan", "banana02": "Banan", "banana03": "Banan", "banana04": "Banan",
    "banana_regime": "Kiść bananów", "banana_smashed": "Zgnieciony banan", "big_purse": "Duża sakiewka",
    "bl_hammer": "Młot", "bottel_02": "Butelka", "bottel_03": "Butelka soku z jagód",
    "bow_classic": "Łuk", "bow_collector": "Łuk Ucznia", "bow_explosive": "Łuk Ognistej Furii",
    "bow_freeze": "Łuk Tchnienia Zimy", "bow_holy": "Łuk Smoczego Rogu", "bow_long": "Długi łuk",
    "bow_poison": "Zatruty łuk", "bow_ropearrow": "Łuk linowy", "bow_sniper": "Elficki łuk",
    "bread01_cooked": "Chleb", "bread01_raw": "Ciasto na chleb", "candlestick_02": "Świecznik",
    "club": "Pałka", "cr_cristal_orange": "Pomarańczowy kryształ", "cr_cristal_purple": "Fioletowy kryształ",
    "cr_cristal_white": "Biały kryształ", "cr_cristal_yellow": "Żółty kryształ",
    "cr_shadowskull": "Czaszka Cieni", "cr_wickerdoll": "Wiklinowa lalka", "cuisse_g": "Pieczony kurczak",
    "cure_poison_potion": "Odtrutka", "daggers": "Sztylety", "daggers_ash": "Sztylety Smoczego Kła",
    "daggers_collector": "Sztylety Ucznia", "daggers_kryss": "Zatruty kris",
    "daggers_kryss_lk": "Kris patroszący", "daggers_light": "Sztylety Błyskawic",
    "daggers_polar": "Sztylety Mrozu", "daggers_shadow": "Sztylety z Cienistej Stali",
    "fish01": "Ryba", "fish02": "Ryba", "fish03": "Ryba", "fishpiece01": "Kawałek ryby",
    "food_ratio02": "Racja żywności", "full_life_potion": "Mikstura pełnego zdrowia", "garlic": "Czosnek",
    "gold_bar": "Sztabka ognistego złota", "ham_dry": "Suszona szynka", "hanged_fishes": "Ryby",
    "hook": "Hak", "jareofmud": "Słój gliny", "key_standard": "Klucz",
    "l02_crystalquest01": "Kryształ Shantiri", "l08_momified_heart": "Zmumifikowane serce",
    "leek01": "Por", "life_potion": "Mikstura zdrowia", "little_purse": "Mała sakiewka",
    "lockpick_01": "Wytrych", "magic_toad": "Magiczny grzyb", "mana_potion": "Mikstura many",
    "mushroom": "Grzyb", "pickaxe01": "Kilof", "pie": "Placek", "player_armor_chainmail": "Kolczuga",
    "player_armor_plate": "Zbroja płytowa", "player_armor_plate_magic": "Zbroja z Cienistej Stali",
    "player_armor_thief": "Strój zabójcy", "player_armor_thief_adv": "Strój mistrza złodziei",
    "player_armor_wizard": "Szata czarodzieja", "player_armor_wizard_adv": "Szata wtajemniczonego",
    "quiver_infinity": "Kołczan bez dna", "red_apple": "Jabłko", "ribs": "Surowe żeberka",
    "ribs_cooked": "Pieczone żeberka", "ring_copper": "Miedziany pierścień",
    "ring_dexterity": "Pierścień Mistrza Broni", "ring_gold": "Złoty pierścień",
    "ring_mana": "Pierścień Magicznego Blasku", "ring_protectfire": "Pierścień Ochrony przed Ogniem",
    "ring_regeneration": "Pierścień Regeneracji", "ring_secondchance": "Pierścień Feniksa",
    "ring_silver": "Srebrny pierścień", "ring_strength": "Pierścień Siły",
    "roasted_chicken": "Pieczony kurczak", "scroll_open": "Notatka", "scroll_rolled": "Zwój",
    "shield_deathknight": "Tarcza Wampirzego Rycerza", "shield_gob": "Drewniana tarcza",
    "shield_guard": "Tarcza strażnika Stonehelm", "shield_lava": "Tarcza Ognia Ziemi",
    "shield_magic": "Tarcza Błyskawic", "shield_necroguard": "Tarcza Czarnego Strażnika",
    "shield_orc": "Tarcza orków", "shield_orc_small": "Puklerz orków", "silver_bar": "Sztabka stali",
    "specter_knife": "Ostrze Pajęczej Bogini", "spiderkey": "Pajęczy klucz",
    "staff_collector": "Kostur Ucznia", "staff_combat": "Kostur bojowy", "staff_fire": "Kostur Władcy Ognia",
    "staff_holy": "Kostur Smoczej Kości", "staff_mana": "Kostur Pożeracza Dusz",
    "staff_shadow": "Kostur z Cienistej Stali", "staff_spell": "Kostur Odbicia",
    "staff_wood": "Drewniany kostur", "stone_potion": "Mikstura kamiennej skóry",
    "sword_bladeonly": "Ostrze", "sword_collector": "Miecz Ucznia", "sword_long": "Długi miecz",
    "sword_of_fire": "Miecz Ognia Ziemi", "sword_orc": "Tasak", "sword_short": "Krótki miecz",
    "sword_silver": "Miecz Smoczego Szponu", "sword_souldrinker": "Pożeracz Dusz",
    "sword_wakizashi": "Jedwabny miecz nag", "sword_wakizashi_ex": "Lepszy jedwabny miecz nag",
    "womb_door_orb": "Czarna kula",
}
# The belt and the game's own panel call an item by one name.
translated = Path(__file__).resolve().parents[1] / "Private/Polski/resource/mm_itemnames_english.txt"
if translated.is_file():
    for key, name in re.findall(r'^[ \t]*"(\w+)_name"[ \t]+"([^"]+)"', translated.read_text(encoding="utf-16"), re.M):
        if key.lower() in NAMES:
            NAMES[key.lower()] = name
# Spell numbers of m_iARXMagicCurSpell and mm_spellshortcut::m_iSpellIdx.
SPELLS = {
    1: ("water_1", "Widzenie w Ciemności"), 3: ("water_3", "Zamrożenie"),
    4: ("water_4", "Urok"), 6: ("fire_1", "Ognista Strzała"), 7: ("fire_2", "Ognista Pułapka"),
    8: ("fire_3", "Kula Ognia"), 9: ("fire_4", "Inferno"),
    12: ("earth_2", "Azyl"),
    16: ("air_1", "Telekineza"), 17: ("air_2", "Leczenie"), 18: ("air_3", "Błyskawica"),
    19: ("air_4", "Osłabienie"),
}
SCRIPTS = "mm/scripts/hud_1600x1200/hud_%s_1600x1200.txt"
CELL = (88, 76)
COLUMNS = 16


def rects(kind):
    text = re.sub(r"//[^\n]*", "", assets.get(SCRIPTS % kind).decode("latin1"))
    out = {}
    for name, body in re.findall(r'"?([\w.\-]+)"?\s*\{([^{}]*)\}', text):
        value = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', body))
        if {"file", "x", "y", "width", "height"} <= set(value):
            x, y, w, h = (int(value[k]) for k in ("x", "y", "width", "height"))
            out[name.lower()] = (value["file"], (x, y, x + w, y + h))
    return out


sheets = {}


def cut(entry):
    name, box = entry
    if name not in sheets:
        material = assets.get("mm/materials/" + name.lower() + ".vmt").decode("latin1")
        base = re.search(r'(?i)"?\$basetexture"?\s+"?([^"\s]+)', material)[1].lower().replace("\\", "/")
        sheets[name] = decode(assets.get("mm/materials/" + base.removesuffix(".vtf") + ".vtf")).convert("RGBA")
    return sheets[name].crop(box)


def model_hash(path):
    """indexHash() of Bridge/bridge.cpp."""
    value = 2166136261
    for byte in path.lower().replace("\\", "/").encode("latin1"):
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return value


def display(name):
    if name in NAMES:
        return NAMES[name]
    match = re.fullmatch(r"scroll_((?:air|fire|earth|water)_[1-4])", name)
    if match:
        return "Zwój: " + next((label for icon, label in SPELLS.values() if icon == match[1]), "nieznany czar")
    return "Księga" if "book" in name else ""


def main():
    items, textures = rects("items"), rects("textures")
    models = {}
    for path in assets.files:
        if path.endswith(".mdl") and path.startswith("mm/models/"):
            models.setdefault(path.rsplit("/", 1)[-1][:-4], []).append(path[3:])
    cells, table, spells = [], {}, {}

    def add(entry):
        icon = cut(entry)
        if icon.size != CELL:
            icon = icon.resize(CELL, Image.Resampling.LANCZOS)
        if not icon.getchannel("A").getbbox():
            return -1  # food has no art in the original atlas either
        cells.append(icon)
        return len(cells) - 1

    for name in sorted(items):
        if name not in models:
            continue
        index, label = add(items[name]), display(name)
        for path in models[name]:
            table["%08x" % model_hash(path)] = dict(cell=index, name=label)
    for number, (icon, label) in SPELLS.items():
        if icon in textures:
            spells[str(number)] = dict(cell=add(textures[icon]), name=label)
    rows = -(-len(cells) // COLUMNS)
    atlas = Image.new("RGBA", (COLUMNS * CELL[0], rows * CELL[1]))
    for index, icon in enumerate(cells):
        atlas.paste(icon, (index % COLUMNS * CELL[0], index // COLUMNS * CELL[1]))
    out = Path(__file__).resolve().parent.parent / "Private/Hud"
    out.mkdir(parents=True, exist_ok=True)
    atlas.save(out / "ui_items.png")
    cut(textures["belt"]).save(out / "ui_belt.png")
    # The frame is an additive texture: brightness becomes opacity.
    frame = cut(textures["cs_select"]).convert("RGB")
    red, green, blue = frame.split()
    frame.putalpha(ImageChops.lighter(ImageChops.lighter(red, green), blue))
    frame.save(out / "ui_select.png")
    # Corners tl tr br bl (100x100), then the eye: 00..04 and its additive glow 01..04.
    strip = Image.new("RGBA", (4 * 100 + 9 * 87, 100))
    # The atlas calls the two upper ones the other way round, and the row below
    # them starts within their last pixels.
    for index, corner in enumerate(("tr", "tl", "br", "bl")):
        strip.paste(cut(textures["corner_framer_" + corner]).crop((0, 0, 100, 97 if index < 2 else 100)), (index * 100, 0))
    for index, eye in enumerate(["stealth_%02d" % n for n in range(5)] + ["stealth_%02d_add" % n for n in range(1, 5)]):
        strip.paste(cut(textures[eye]), (400 + index * 87, 0))
    strip.save(out / "ui_use.png")
    (out / "ui_items.json").write_text(json.dumps(
        dict(cell=CELL, columns=COLUMNS, items=table, spells=spells), ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("UI export:", len(table), "items,", len(spells), "spells ->", out)


if __name__ == "__main__":
    main()
