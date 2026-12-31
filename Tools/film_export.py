"""Original BIK films and menu music in a form UE can play. Local use only.

Writes $RB_BASE/Film/<name>.{mjpg,idx,wav} and $RB_BASE/Music/menu.wav from the
marked RB_HOST copy, which is only read. MJPEG + PCM, because UE 5.9 on Linux
has no dependable player for BIK with sound. Existing files are kept; --force
rebuilds. --track picks the language (0 = first track of the file).
"""
import argparse
import os
import struct
import subprocess
import sys
from pathlib import Path

# demo_end belongs to the demo only; the logos are not used by the mod.
FILMS = ("Intro", "cutscene_phenrig_briefing", "cutscene_dinner",
         "cutscene_phenrig_briefing_demonic", "cutscene_boat_nightmare", "death",
         "altar_leanna", "altar_xana", "zig_leanna", "zig_xana")
MUSIC = "mm/sound/arkane/music/menu.wav"


def film(source, out, name, track):
    tmp = out / (name + ".part")
    video, sound = tmp.with_suffix(".mjpg.part"), tmp.with_suffix(".wav.part")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source),
                    "-map", "0:v:0", "-c:v", "mjpeg", "-q:v", "5", "-pix_fmt", "yuvj420p",
                    "-f", "mjpeg", str(video),
                    "-map", f"0:a:{track}", "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                    "-f", "wav", str(sound)], check=True)
    rate = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=r_frame_rate", "-of", "csv=p=0", str(source)],
                          capture_output=True, text=True, check=True).stdout.strip().split("/")
    fps = int(rate[0]) / int(rate[1] if len(rate) > 1 else 1)
    data = video.read_bytes()
    # 0xFF is stuffed inside JPEG scan data, so FF D8 FF only starts a frame.
    offsets, at = [], data.find(b"\xff\xd8\xff")
    while at >= 0:
        offsets.append(at)
        at = data.find(b"\xff\xd8\xff", at + 3)
    if not offsets:
        raise SystemExit(f"{name}: brak klatek")
    offsets.append(len(data))
    os.replace(video, out / (name + ".mjpg"))
    os.replace(sound, out / (name + ".wav"))
    # The index appears last: the player treats it as "this film is ready".
    idx = out / (name + ".idx.part")
    idx.write_text(f"{fps:g}\n" + "".join(f"{v}\n" for v in offsets))
    os.replace(idx, out / (name + ".idx"))
    print(f"{name}: {len(offsets) - 1} klatek, {fps:g} fps, {len(data) >> 20} MB", flush=True)


def vpk_read(host, wanted):
    """One file from the VPK directories of the copy, or None."""
    for folder in sorted(Path(host, "game/vpks").glob("*dir.vpk")):
        tree = folder.read_bytes()
        at = 28 if struct.unpack_from("<I", tree, 4)[0] == 2 else 12

        def word():
            nonlocal at
            end = tree.index(b"\0", at)
            value, at = tree[at:end].decode("latin1"), end + 1
            return value

        while ext := word():
            while path := word():
                while name := word():
                    _, pre, arch, off, length, _ = struct.unpack_from("<IHHIIH", tree, at)
                    at += 18
                    head, at = tree[at:at + pre], at + pre
                    if f"{path}/{name}.{ext}".lower() == wanted and arch != 0x7fff:
                        with open(folder.with_name(folder.name.replace("dir", f"{arch:03d}")), "rb") as h:
                            h.seek(off)
                            return head + h.read(length)
    return None


def music(host, out):
    """menu_3d plays it through the soundscape Menu_Zic, looping the whole file."""
    raw = vpk_read(host, MUSIC)
    if raw is None:
        raise SystemExit("Brak " + MUSIC)
    chunks, at = {}, 12
    while at + 8 <= len(raw):
        kind, size = raw[at:at + 4], struct.unpack_from("<I", raw, at + 4)[0]
        chunks.setdefault(kind, raw[at + 8:at + 8 + size])
        at += 8 + size + (size & 1)
    fmt, data = chunks[b"fmt "][:16], chunks[b"data"]
    body = (b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt
            + b"data" + struct.pack("<I", len(data)) + data)
    part = out / "menu.wav.part"
    part.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    os.replace(part, out / "menu.wav")
    print(f"menu.wav: {len(data) >> 20} MB", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("names", nargs="*", help="domyślnie wszystkie filmy")
    p.add_argument("--track", type=int, default=0)
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    root = Path(__file__).resolve().parent.parent
    base = Path(os.environ.get("RB_BASE") or root / "Private")
    host = Path(os.environ.get("RB_HOST") or "/nonexistent")
    if not (host / ".ashen-l00-sandbox").is_file():
        sys.exit("Brak kopii gry ze znacznikiem .ashen-l00-sandbox (RB_HOST).")
    films, tunes = base / "Film", base / "Music"
    films.mkdir(parents=True, exist_ok=True)
    tunes.mkdir(parents=True, exist_ok=True)
    if args.force or not (tunes / "menu.wav").is_file():
        music(host, tunes)
    media = {f.stem.lower(): f for f in (host / "game/mm/media").glob("*.bik")}
    for name in args.names or FILMS:
        key = name.lower()
        if key not in media:
            print("Brak filmu:", name, file=sys.stderr)
        elif args.force or not (films / (key + ".idx")).is_file():
            film(media[key], films, key, args.track)


if __name__ == "__main__":
    main()
