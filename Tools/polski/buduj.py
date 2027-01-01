"""Polish text files for the local game copy, from the translations.

    RB_HOST=... python3 -B Tools/polski/buduj.py [--z katalog] [--check]

Reads pl-*.json ({"id": "text"}; ids as in wyciag.py) from Runs/polski, or the
copy kept in Private/Polski/tlumaczenie.json, and writes to Private (game data,
never published):
 Polski/resource/...       the game's own text files, same encoding, keys, order
                           and comments; only translated values differ.
                           Bridge/language.py lays them over the game copy.
 Scenes/pl/<map>.json      captions of the cutscenes (Tools/scenes_export.py)
 Scenes/[pl/]okrzyki.txt   spoken line of every voice file (AshenCalls.h)
Texts without a translation, or with a broken marker, stay English.
dodatkowe-pl.json ({"key": "text"}) beside them is optional: spoken lines the
English files never had, listed by --brakujace (to dodatkowe.json).
--check only verifies the written files against the original.
"""
import collections
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools"))
import assets

OUT = ROOT / "Private/Polski"
BOM = b"\xff\xfe"
ENTRY = re.compile(r'^([ \t]*"([^"\n]+)"[ \t]+")((?:[^"\\]|\\.)*)"', re.M)
MARK = re.compile(r"%[+\w]+%|%s\d|\$\w+\$|\\n|<[^>]*>")


def sources():
    names = sorted(k for k in assets.files if re.fullmatch(r"mm/resource/english/[^/]*\.txt", k))
    return names + ["mm/resource/mm_itemnames_english.txt"]


def read(name):
    raw = assets.get(name)
    if raw[:2] != BOM:
        raise SystemExit(f"{name}: inne kodowanie niż UTF-16 LE")
    return raw[2:].decode("utf-16-le")


def entries(text):
    """(key, value, start, end) of every line "key" "value"; comments never match."""
    return [(m[2], m[3], m.start(3), m.end(3)) for m in ENTRY.finditer(text)]


def translatable(key, value):
    return (key.lower() != "language" and not key.startswith("[")
            and re.search("[A-Za-z]{2}", re.sub(r"<[^>]*>", "", value)))


def problem(old, new):
    if not isinstance(new, str) or not new.strip():
        return "pusty"
    if re.search(r'["\n\r\t]', new) or re.search(r"\\(?!n)", new):
        return "niedozwolony znak"
    if collections.Counter(MARK.findall(old)) != collections.Counter(MARK.findall(new)):
        return "znaczniki"
    return ""


def translations(folder):
    found = {}
    kept = OUT / "tlumaczenie.json"
    for path in sorted(folder.glob("pl-*.json")) or [kept] * kept.is_file():
        found.update((int(k), v) for k, v in json.loads(path.read_text(encoding="utf-8")).items())
    return found


def build(words):
    """File name -> text. Ids count the translatable entries in file order."""
    listed = ROOT / "Runs/polski/teksty.json"
    listed = json.loads(listed.read_text(encoding="utf-8")) if listed.is_file() else None
    files, number, done, bad = {}, 0, 0, []
    for name in sources():
        text, parts, last = read(name), [], 0
        for key, value, start, end in entries(text):
            if not translatable(key, value):
                continue
            if listed and (number >= len(listed) or (listed[number]["klucz"], listed[number]["en"]) != (key, value)):
                raise SystemExit(f"{name}: numeracja nie zgadza się z teksty.json przy {number} ({key})")
            new = words.get(number)
            if new is not None:
                why = problem(value, new)
                if why:
                    bad.append((number, key, why))
                else:
                    parts += [text[last:start], new.replace(" -- ", " – ")]
                    last, done = end, done + 1
            number += 1
        files[name] = "".join(parts) + text[last:]
    if listed and number != len(listed):
        raise SystemExit(f"Wpisów {number}, w teksty.json {len(listed)}")
    return files, number, done, bad


def target(name):
    return OUT / name.removeprefix("mm/")


def check():
    """Every key of the original once, same order, everything else untouched."""
    wrong = 0
    for name in sources():
        old, path = read(name), target(name)
        try:
            raw = path.read_bytes()
            new = raw[2:].decode("utf-16-le")
        except (OSError, UnicodeDecodeError) as error:
            print("BŁĄD", name, type(error).__name__)
            wrong += 1
            continue
        a, b = entries(old), entries(new)
        frame = [ENTRY.sub(lambda m: m[1] + '"', t) for t in (old, new)]
        if raw[:2] != BOM or [x[0] for x in a] != [x[0] for x in b] or frame[0] != frame[1]:
            print("BŁĄD", name, "klucze, kolejność albo komentarze różnią się od oryginału")
            wrong += 1
        same = collections.Counter(x[0].lower() for x in a)
        twice = sorted(k for k, n in same.items() if n > 1)
        if twice:    # the game's own duplicates, kept as they are
            print("uwaga", name, "powtórzone już w oryginale:", ", ".join(twice[:8]), f"({len(twice)})")
    print("plików", len(sources()), "błędów", wrong)
    return wrong


def missing(folder):
    """Voice files without an English line whose text exists in other languages."""
    import scenes_export
    known = scenes_export.calls(scenes_export.captions())
    other = {}
    for language in ("french", "german", "russian"):
        for name in sorted(assets.files):
            if re.fullmatch(rf"mm/resource/{language}/closecaption_speech_\w+\.txt", name):
                for key, value, *_ in entries(scenes_export.decoded(name)):
                    if re.search(r"\w", re.sub(r"<[^>]*>", "", value)):
                        other.setdefault(key.lower(), {}).setdefault(language[:2], value)
    rows = []
    for name in sorted(assets.files):
        wave = name.removeprefix("mm/sound/")
        if not re.fullmatch(r"arkane/english/.*\.wav", wave) or wave in known:
            continue
        key = wave.rsplit("/", 1)[1][:-4]
        # The Russian file has no moans and grunts, so it tells real lines apart.
        if "ru" in other.get(key, {}):
            rows.append({"klucz": key, "plik": wave, **other[key]})
    (folder / "dodatkowe.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    print("brakujących kwestii", len(rows), "->", folder / "dodatkowe.json")


def main():
    args = sys.argv[1:]
    if "--check" in args:
        return 1 if check() else 0
    folder = Path(args[args.index("--z") + 1]) if "--z" in args else ROOT / "Runs/polski"
    if "--brakujace" in args:
        return missing(folder)
    words = translations(folder)
    if not words:
        raise SystemExit(f"Brak tłumaczeń pl-*.json w {folder}")
    files, total, done, bad = build(words)
    for name, text in files.items():
        path = target(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_bytes(BOM + text.encode("utf-16-le"))
        os.replace(temp, path)
    (OUT / "tlumaczenie.json").write_text(
        json.dumps({str(k): words[k] for k in sorted(words)}, ensure_ascii=False, indent=0), encoding="utf-8")
    if (folder / "dodatkowe-pl.json").is_file():
        (OUT / "dodatkowe.json").write_bytes((folder / "dodatkowe-pl.json").read_bytes())
    print(f"wpisów {total}, po polsku {done}, po angielsku {total - done}")
    for number, key, why in bad[:40]:
        print("pominięte", number, key, why)
    wrong = check()
    for language in ("polish", "english"):
        subprocess.run([sys.executable, "-B", str(ROOT / "Tools/scenes_export.py")], check=True,
                       env={**os.environ, "RB_SCENES_LANG": language})
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
