"""Art and Polish texts of the UE character sheet: python3 Tools/sheet_export.py

Reads the archives of the private game copy (RB_HOST) and the translation in
Private/Polski, writes to Private/Hud (AshenSheet.h loads them):
 sheet_panel0..2.png  the game's combat, magic and other skill panels,
 sheet_icons.png      skill icons lit and unlit, level pips, tabs, empty slots,
 sheet_food.png       small pictures of the models the game has no icon for (food),
 sheet_left.png, sheet_mid.png  frames cut from the game's inventory panel,
 sheet.json           where everything lies, skill and item names and texts.
The panels and frames are toned from the original violet grey to dark leather
and brass. The output is game data: it stays local and is never published.
"""
import json
import os
import re
from pathlib import Path

import ui_export
import assets
from PIL import Image
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "Private/Hud"

# Field of the sheet -> skill, from client.dll 241f9cd0 (jump table 241f9d84).
FIELDS = {60: "combat", 61: "projectile", 62: "critical_hit", 63: "extra_damage", 64: "adrenaline",
          65: "stamina", 66: "focus", 67: "extra_health", 68: "extra_mana", 69: "stealth", 70: "mechanism",
          71: "poison_recovery", 72: "fast_metabolism", 73: "mana_regeneration", 75: "magic_0", 76: "magic_1",
          78: "magic_3", 79: "magic_9", 82: "magic_5", 83: "magic_12", 84: "magic_11", 85: "magic_6",
          86: "magic_7", 87: "magic_13", 88: "magic_8", 90: "magic_15"}
ICONS = {"combat": "Skico_Melee", "projectile": "Skico_Proj", "critical_hit": "Skico_Critic",
         "extra_damage": "Skico_Extra_Damage", "adrenaline": "Skico_Adrenaline_F", "stamina": "Skico_Stamina",
         "focus": "Skico_Focus", "extra_health": "Skico_Extra_Health", "extra_mana": "Skico_Extra_Mana",
         "stealth": "Skico_Stealth", "mechanism": "Skico_LockPick", "poison_recovery": "Skico_Poison_R",
         "fast_metabolism": "Skico_Fast_M", "mana_regeneration": "Skico_Mana_R", "magic_0": "Spico_Wizard_E",
         "magic_1": "Spico_Fire_Trap", "magic_3": "Spico_Flame_A", "magic_5": "Spico_Freeze",
         "magic_6": "Spico_Fireball", "magic_7": "Spico_Lightning_B", "magic_8": "Spico_Inferno",
         "magic_9": "Spico_Cure_W", "magic_11": "Spico_Charm", "magic_12": "Spico_Telekynesis",
         "magic_13": "Spico_Magic_R", "magic_15": "Spico_Shrink"}
PIPS = {60: 195, 61: 198, 62: 201, 63: 203, 67: 206, 68: 209, 69: 212}  # first pip of a skill

# Model file name -> key of mm_itemnames where the two differ.
ITEMS = {
    "sword_short": "sword_short", "sword_long": "sword", "sword_of_fire": "sword_fire", "sword_orc": "Cleaver",
    "sword_silver": "sword_silver", "sword_souldrinker": "soul_drinker", "sword_wakizashi": "wakizashi",
    "sword_wakizashi_ex": "wakizashi_ex", "sword_bladeonly": "sword_bladeonly",
    "sword_collector": "sword_collector", "daggers": "dagger", "daggers_ash": "dagger_ash",
    "daggers_collector": "dagger_collector", "daggers_kryss": "dagger_kryss",
    "daggers_kryss_lk": "dagger_kryss_lk", "daggers_light": "dagger_light", "daggers_polar": "dagger_polar",
    "daggers_shadow": "dagger_shadow", "bl_hammer": "hammer", "bow_classic": "bow", "bow_ropearrow": "bow_rope",
    "staff_wood": "staff_wooden", "life_potion": "potion_life", "mana_potion": "potion_mana",
    "stone_potion": "potion_stone", "cure_poison_potion": "potion_cure_poison",
    "full_life_potion": "potion_full", "big_purse": "purse_big", "little_purse": "purse_little",
    "bread01_cooked": "bread01_cooked", "bread01_raw": "bread01_raw", "banana01": "banana01",
    "banana02": "banana01", "banana03": "banana01", "fish02": "fish", "fish03": "fish", "fishpiece01": "fish",
    "red_apple": "apple", "ribs": "ribs_raw", "cuisse_g": "roasted_chicken", "candlestick_02": "candle_stick",
    "shield_deathknight": "shield_death", "shield_necroguard": "shield_necro",
    "player_armor_chainmail": "player_armor_chain", "player_armor_plate_magic": "player_armor_magic",
    "player_armor_wizard": "player_armor_robe", "player_armor_wizard_adv": "player_armor_robe_ADV",
    "player_armor_thief_adv": "player_armor_thief_ADV", "ring_strength": "ring_strength+1",
    "l02_crystalquest01": "crystal_quest", "cr_shadowskull": "shadow_skull",
}


def tokens():
    """Polish texts; the translated file, or the game's English one."""
    local = ROOT / "Private/Polski/resource/mm_itemnames_english.txt"
    data = local.read_bytes() if local.is_file() else assets.get("mm/resource/mm_itemnames_english.txt")
    text = data.decode("utf-16")
    found = re.findall(r'^[ \t]*"([^"\n]+)"[ \t]+"((?:\\.|[^"\\])*)"', text, re.M)
    return {key.lower(): value for key, value in found}


def clean(text):
    """Without the game's markup and without sentences whose numbers only the game knows."""
    text = text.replace("\\n", "\n").replace('\\"', '"')
    text = re.sub(r"@B(.*?)@", r"\1", text).replace("@", "")
    lines = [line.strip() for line in text.split("\n") if "$" not in line]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def leather(image):
    """Violet grey of the original -> brown leather with brass where it was light."""
    stops = ((0, (9, 6, 4)), (24, (24, 17, 11)), (48, (43, 30, 19)), (90, (92, 67, 38)),
             (150, (160, 126, 68)), (210, (216, 184, 112)), (255, (250, 233, 188)))
    tables = []
    for channel in range(3):
        table = []
        for value in range(256):
            for (a, low), (b, high) in zip(stops, stops[1:]):
                if a <= value <= b:
                    table.append(round(low[channel] + (high[channel] - low[channel]) * (value - a) / (b - a)))
                    break
        tables.append(table)
    grey = image.convert("L")
    return Image.merge("RGBA", [grey.point(t) for t in tables] + [image.getchannel("A")])


def frame(panel, width, height):
    """A frame of any size: the corners of the inventory panel, its rails tiled."""
    corner, rail = 60, 44
    bottom_left = panel.crop((10, 344 - corner - 2, 10 + corner, 342))
    bottom_right = panel.crop((1340 - corner - 2, 344 - corner - 2, 1338, 342))
    bottom = panel.crop((400, 342 - rail, 880, 342))
    left = panel.crop((10, 100, 10 + rail, 280))
    right = panel.crop((1338 - rail, 100, 1338, 280))
    out = Image.new("RGBA", (width, height), (17, 12, 9, 247))
    for x in range(corner, width - corner, bottom.width):
        piece = bottom.crop((0, 0, min(bottom.width, width - corner - x), rail))
        out.paste(piece, (x, height - rail))
        out.paste(piece.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (x, 0))
    for y in range(corner, height - corner, left.height):
        h = min(left.height, height - corner - y)
        out.paste(left.crop((0, 0, rail, h)), (0, y))
        out.paste(right.crop((0, 0, rail, h)), (width - rail, y))
    for piece, x, y in ((bottom_left, 0, height - corner), (bottom_right, width - corner, height - corner),
                        (bottom_left.transpose(Image.Transpose.FLIP_TOP_BOTTOM), 0, 0),
                        (bottom_right.transpose(Image.Transpose.FLIP_TOP_BOTTOM), width - corner, 0)):
        base = Image.new("RGBA", piece.size, (17, 12, 9, 247))
        base.alpha_composite(piece)
        out.paste(base, (x, y))
    # Holes of the cut pieces stay leather, not a window into the game.
    back = Image.new("RGBA", out.size, (17, 12, 9, 247))
    back.alpha_composite(out)
    return back


def texture(dirs, name):
    """The $basetexture of a model material, or plain grey."""
    for folder in dirs:
        key = ("mm/materials/" + folder.replace("\\", "/") + name + ".vmt").lower().replace("//", "/")
        if key not in assets.files:
            continue
        base = re.search(r'(?i)\$basetexture"?[ \t]+"?([^"\r\n\t]+)', assets.get(key).decode("latin1"))
        if base:
            path = "mm/materials/" + base[1].strip().lower().replace("\\", "/").removesuffix(".vtf") + ".vtf"
            if path in assets.files:
                return np.asarray(ui_export.decode(assets.get(path)).convert("RGB"), dtype=np.float32)
    return np.full((4, 4, 3), 128, dtype=np.float32)


def picture(path, width=88, height=76, zoom=4):
    """An item seen along its thinnest side, long side rising, lit from the upper left."""
    import model

    _, _, vertices, parts, dirs = model.data(path[3:])
    used = np.unique(np.concatenate([faces.ravel() for _, faces in parts]))
    points = vertices[used, 4:7].astype(np.float64)
    centre = (points.min(0) + points.max(0)) / 2
    _, _, axes = np.linalg.svd(points - points.mean(0), full_matrices=False)
    right, up, view = axes
    if up[2] < 0:
        up = -up
    view = np.cross(right, up)
    # A little from above, so that round things keep their volume.
    tilt = np.radians(28)
    up, view = up * np.cos(tilt) + view * np.sin(tilt), view * np.cos(tilt) - up * np.sin(tilt)
    turn = np.radians(30)
    x_axis = right * np.cos(turn) - up * np.sin(turn)
    y_axis = right * np.sin(turn) + up * np.cos(turn)
    flat = np.stack([(vertices[:, 4:7] - centre) @ x_axis, (vertices[:, 4:7] - centre) @ y_axis], 1)
    low, high = flat[used].min(0), flat[used].max(0)
    w, h = width * zoom, height * zoom
    scale = .86 * min(w / max(high[0] - low[0], 1e-3), h / max(high[1] - low[1], 1e-3))
    screen = (flat - (low + high) / 2) * scale * (1, -1) + (w / 2, h / 2)
    depth = (vertices[:, 4:7] - centre) @ view
    light = -.45 * x_axis + .6 * y_axis + .65 * view
    light /= np.linalg.norm(light)
    colour = np.zeros((h, w, 4), np.float32)
    nearest = np.full((h, w), -np.inf)
    for name, faces in parts:
        image = texture(dirs, name)
        th, tw = image.shape[:2]
        for face in faces:
            p = screen[face]
            x0, y0 = np.maximum(np.floor(p.min(0)).astype(int), 0)
            x1, y1 = np.minimum(np.ceil(p.max(0)).astype(int) + 1, (w, h))
            area = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
            if x1 <= x0 or y1 <= y0 or abs(area) < 1e-9:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
            b = ((gx - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (gy - p[0, 1])) / area
            c = ((p[1, 0] - p[0, 0]) * (gy - p[0, 1]) - (gx - p[0, 0]) * (p[1, 1] - p[0, 1])) / area
            a = 1 - b - c
            weights = np.stack([a, b, c], -1)
            z = weights @ depth[face]
            box = nearest[y0:y1, x0:x1]
            hit = (a >= -1e-6) & (b >= -1e-6) & (c >= -1e-6) & (z > box)
            if not hit.any():
                continue
            uv = weights[hit] @ vertices[face, 10:12]
            normal = weights[hit] @ vertices[face, 7:10]
            normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-6)
            shade = .55 + .75 * np.clip(normal @ light, 0, 1)
            texel = image[(uv[:, 1] % 1 * th).astype(int) % th, (uv[:, 0] % 1 * tw).astype(int) % tw]
            box[hit] = z[hit]
            colour[y0:y1, x0:x1][hit] = np.concatenate(
                [np.clip(texel * shade[:, None], 0, 255), np.full((len(shade), 1), 255)], 1)
    return Image.fromarray(colour.astype(np.uint8), "RGBA").resize((width, height), Image.Resampling.LANCZOS)


def pictures(items):
    """Render what ui_items has no icon for; only things a bag can hold."""
    art = OUT / "ui_items.json"
    have = json.loads(art.read_text(encoding="utf-8"))["items"] if art.is_file() else {}
    cells = []
    for path in sorted(assets.files):
        if not (path.startswith("mm/models/") and path.endswith(".mdl")):
            continue
        if not (path.startswith("mm/models/items/") or "/bottel" in path):
            continue
        key = "%08x" % ui_export.model_hash(path[3:])
        if key not in items or have.get(key, {}).get("cell", -1) >= 0:
            continue
        try:
            cells.append((key, picture(path)))
        except Exception as error:  # one broken model keeps its name as text
            print("no picture", path, type(error).__name__, error)
    columns = 8
    atlas = Image.new("RGBA", (88 * columns, 76 * max(1, -(-len(cells) // columns))))
    for index, (key, image) in enumerate(cells):
        x, y = index % columns * 88, index // columns * 76
        atlas.paste(image, (x, y))
        items[key]["picture"] = [x, y, 88, 76]
    atlas.save(OUT / "sheet_food.png")
    return len(cells)


def filled(panel):
    """The original panel leaves a notch in its left rail where another panel lay."""
    panel = panel.copy()
    strip = panel.crop((0, 130, 48, 258))
    for y in range(255, panel.height, strip.height):
        under = strip.crop((0, 0, 48, min(strip.height, panel.height - y)))
        under.alpha_composite(panel.crop((0, y, 48, y + under.height)))
        panel.paste(under, (0, y))
    return panel


def layout():
    """Rectangles of the Skills section of the sheet, relative to the panel."""
    text = assets.get("mm/scripts/hud_1600x1200/mm_charsheet_positions.txt").decode("latin1")
    text = re.sub(r"//[^\n]*", "", text)
    body = re.search(r"Skills\s*\{([^{}]*)\}", text)[1]
    rects = {int(n): [int(v) for v in values.split()] for n, values in re.findall(r'"(\d+)"\s*"([^"]*)"', body)}
    x0, y0 = rects[59][:2]
    return {n: [x - x0, y - y0, w, h] for n, (x, y, w, h) in rects.items()}


def main():
    textures = ui_export.rects("textures")
    words = tokens()
    where = layout()
    OUT.mkdir(parents=True, exist_ok=True)

    def cut(name):
        return ui_export.cut(textures[name.lower()])

    for index, name in enumerate(("cs_combat_panel", "cs_spells_panel", "cs_miscs_panel")):
        filled(leather(cut(name))).save(OUT / ("sheet_panel%d.png" % index))
    inventory = leather(cut("inventory_panel"))
    frame(inventory, 900, 920).save(OUT / "sheet_left.png")
    frame(inventory, 600, 920).save(OUT / "sheet_mid.png")

    cells = []
    for field, skill in FIELDS.items():
        for state in ("_ON", "_OFF"):
            cells.append((skill + state.lower(), cut("cs_" + ICONS[skill] + state)))
    cells += [("pip_on", cut("cs_combat_skill_level_ON")), ("pip_off", cut("cs_combat_skill_level_OFF"))]
    cells += [("ghost%d" % n, cut("cs_ghost_" + kind)) for n, kind in enumerate(("weapon", "shield", "armor", "ring"))]
    cells += [("tab%d" % n, cut("cs_skills_tab_" + kind)) for n, kind in enumerate(("combat", "magic", "miscs"))]
    size, columns = 90, 10
    atlas = Image.new("RGBA", (size * columns, size * -(-len(cells) // columns)))
    icons = {}
    for index, (name, image) in enumerate(cells):
        x, y = index % columns * size, index // columns * size
        atlas.paste(image, (x, y))
        icons[name] = [x, y, image.width, image.height]
    atlas.save(OUT / "sheet_icons.png")

    info = assets.get("mm/scripts/mm_skills_infos.txt").decode("latin1")
    info = re.sub(r"//[^\n]*", "", info)
    requires = {name: [r for r in value.split("|") if r]
                for name, value in re.findall(r'"(\w+)"\s*\{\s*"requires"\s*"([^"]*)"', info)}
    skills = {}
    for field, skill in FIELDS.items():
        x, y, w, h = where[field]
        panel = 0 if field < 65 else 2 if field < 75 else 1
        levels = [clean(words[key]) for n in (1, 2, 3) if (key := "skilldesc_%s_%d" % (skill, n)) in words]
        if not levels:
            levels = [clean(words.get("skilldesc_" + skill, ""))]
        pips = [where[PIPS[field] + n] for n in range(len(levels))] if field in PIPS else []
        skills[str(field)] = dict(key=skill, name=words.get("skillname_" + skill, skill), panel=panel,
                                  rect=[x, y, w, h], pips=pips, text=levels, requires=requires.get(skill, []))

    names = {name.lower(): key for name, key in ITEMS.items()}
    items = {}
    for path in assets.files:
        if not (path.startswith("mm/models/") and path.endswith(".mdl")):
            continue
        stem = path.rsplit("/", 1)[-1][:-4]
        key = names.get(stem, stem)
        spell = re.fullmatch(r"scroll_((?:air|fire|earth|water)_[1-4])", stem)
        label = words.get(key.lower() + "_name") or ui_export.display(stem)
        text = words.get(key.lower() + "_description") or words.get(key.lower() + "_desc") or ""
        if spell:
            label = ui_export.display(stem)
            text = "Po użyciu uczy zaklęcia zapisanego na zwoju."
        if not label:
            continue
        required = "$skill$" in text
        items["%08x" % ui_export.model_hash(path[3:])] = dict(name=label, text=clean(text), requires=required)

    drawn = pictures(items)
    (OUT / "sheet.json").write_text(json.dumps(
        dict(version=1, tabs=[words.get(k, d) for k, d in (("combat_panel_title", "Walka"),
             ("magic_panel_title", "Magia"), ("misc_panel_title", "Inne"))],
             panel=[435, 390], skills=skills, icons=icons, items=items), ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("Sheet export:", len(skills), "skills,", len(items), "item models,", drawn, "rendered ->", OUT)


if __name__ == "__main__":
    main()
