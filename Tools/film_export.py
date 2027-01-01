"""Original BIK films and menu music in a form UE can play. Local use only.

Writes $RB_BASE/Film/<name>.{mjpg,idx,wav} and $RB_BASE/Music/menu.wav from the
marked RB_HOST copy, which is only read. MJPEG + PCM, because UE 5.9 on Linux
has no dependable player for BIK with sound. Existing files are kept; --force
rebuilds. --track picks the language (0 = first track of the file).
With --hd-tool, writes 1440p to --out and resumes from encoded batches there.
The 720p --reference indexes set a byte budget; no video is read from them.
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

# demo_end belongs to the demo only; the logos are not used by the mod.
FILMS = ("Intro", "cutscene_phenrig_briefing", "cutscene_dinner",
         "death", "cutscene_phenrig_briefing_demonic", "cutscene_boat_nightmare",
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


HD_MODELS = {"realesr-animevideov3": 2, "realesrgan-x4plus": 4}
HD_SIZE = "2560:1440"
FFMPEG = ("ffmpeg", "-nostdin", "-v", "error", "-y", "-filter_threads", "2",
          "-filter_complex_threads", "2")


def probe_video(source):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
        "-show_entries", "stream=r_frame_rate,nb_read_packets", "-of", "json", source
    ])
    stream = json.loads(raw)["streams"][0]
    return Fraction(stream["r_frame_rate"]), int(stream["nb_read_packets"])


def extract_frames(source, first, count, fps, folder):
    # Seek to the preceding keyframe and let FFmpeg discard frames before first.
    micros = first * 1_000_000 // fps
    subprocess.run([*FFMPEG, "-ss", f"{micros // 1_000_000}.{micros % 1_000_000:06d}",
                    "-threads", "2", "-i", source, "-map", "0:v:0", "-an",
                    "-frames:v", str(count), "-fps_mode", "passthrough",
                    "-threads", "2", "-compression_level", "1", folder / "%08d.png"], check=True)
    if sum(1 for _ in folder.glob("*.png")) != count:
        raise RuntimeError(f"{source.name}: niepełna porcja od klatki {first}")


def upscale_frames(source, target, tool, model, slot, timer):
    while subprocess.run(["pgrep", "-x", "mm.exe"], stdout=subprocess.DEVNULL).returncode == 0:
        time.sleep(5)
    # Time the process inside the slot, excluding GPU queue time. Bash provides
    # time on systems without the optional /usr/bin/time package.
    measure = 'timer=$1; shift; TIMEFORMAT=%R; { time timeout -k 5s 170s "$@" 2>&3; } 3>&2 2>"$timer"'
    with timer.with_suffix(".log").open("wb") as log:
        subprocess.run([slot, "render", "bash", "-c", measure, "_", timer,
                        tool, "-i", source, "-o", target, "-m", tool.parent / "models",
                        "-n", model, "-s", str(HD_MODELS[model]), "-j", "1:2:1",
                        "-f", "jpg"], check=True, stdout=subprocess.DEVNULL, stderr=log)


def encode_frames(source, enhanced, fps, count, output, budget, mix):
    base = [*FFMPEG, "-framerate", str(fps), "-threads", "2", "-i",
            enhanced / "%08d.jpg"]
    resize = f"scale={HD_SIZE}:flags=lanczos"
    if mix == 1:
        base += ["-vf", resize]
    else:
        base += ["-framerate", str(fps), "-threads", "2", "-i", source / "%08d.png",
                 "-filter_complex", f"[0:v]{resize},format=yuvj420p[a];"
                 f"[1:v]{resize},format=yuvj420p[b];"
                 f"[a][b]blend=all_mode=normal:all_opacity={mix:.6f}:shortest=1"]
    for quality in (5, 7, 10, 14, 20, 28, 31):
        subprocess.run([*base, "-frames:v", str(count), "-c:v", "mjpeg",
                        "-threads", "2", "-q:v", str(quality), "-pix_fmt", "yuvj420p",
                        "-f", "mjpeg", output], check=True)
        if not budget or output.stat().st_size <= budget:
            return quality
    raise RuntimeError(f"Porcja przekracza budżet {budget} B")


def jpeg_lengths(part):
    packets = subprocess.check_output([
        "ffprobe", "-v", "error", "-f", "mjpeg", "-show_entries",
        "packet=size", "-of", "csv=p=0", part
    ], text=True)
    lengths = [int(size) for size in packets.splitlines()]
    if sum(lengths) != part.stat().st_size:
        raise RuntimeError(f"{part}: niezgodny indeks MJPEG")
    return lengths


def hd_film(source, out, name, args):
    fps, frames = probe_video(source)
    scratch = out / ".porcje" / name
    scratch.mkdir(parents=True, exist_ok=True)
    with (scratch / "lock").open("wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        hd_film_locked(source, out, name, args, fps, frames, scratch)


def hd_film_locked(source, out, name, args, fps, frames, scratch):
    idx = out / f"{name}.idx"
    video = out / f"{name}.mjpg"
    sound = out / f"{name}.wav"
    reference = args.reference / f"{name}.idx"
    reference_data = reference.read_bytes()
    rate, *baseline = reference_data.decode().splitlines()
    offsets = [int(value) for value in baseline]
    if len(offsets) != frames + 1 or rate != f"{float(fps):g}":
        raise RuntimeError(f"{reference}: odmienna liczba klatek lub FPS")
    stamp = scratch / "config.json"
    config = {"source": str(source), "mtime": source.stat().st_mtime_ns,
              "bytes": source.stat().st_size, "frames": frames, "fps": str(fps),
              "tool": args.tool_hashes, "model": args.model, "mix": args.mix,
              "reference": hashlib.sha256(reference_data).hexdigest(), "track": args.track}
    if stamp.exists() and json.loads(stamp.read_text()) != config:
        raise RuntimeError(f"{scratch}: zmieniono parametry; wybierz nowy katalog wyjściowy")
    if idx.is_file() and video.is_file() and sound.is_file() and not args.force:
        if stamp.is_file():
            return
        raise RuntimeError(f"{idx}: istniejący eksport bez konfiguracji HD")
    if not stamp.exists():
        part_stamp = stamp.with_suffix(".part")
        part_stamp.write_text(json.dumps(config))
        os.replace(part_stamp, stamp)

    parts = []
    first = 0
    chunk = args.chunk_frames
    while first < frames:
        part = scratch / f"{first:08d}.mjpg"
        if part.is_file():
            lengths = jpeg_lengths(part)
        else:
            count = min(chunk, frames - first)
            budget = 4 * (offsets[first + count] - offsets[first])
            work = scratch / "robocze"
            if work.exists():
                shutil.rmtree(work)
            work.mkdir()
            original, enhanced = work / "bik", work / "model"
            original.mkdir()
            enhanced.mkdir()
            timer = scratch / f"{first:08d}.czas"
            try:
                extract_frames(source, first, count, fps, original)
                try:
                    upscale_frames(original, enhanced, args.hd_tool, args.model, args.slot, timer)
                except subprocess.CalledProcessError as err:
                    if err.returncode not in (124, 137) or count == 1:
                        raise
                    chunk = count // 2
                    print(f"{name}: limit czasu GPU od {first}, ponawiam po {chunk} klatek",
                          flush=True)
                    continue
                pending = work / "video.mjpg"
                quality = encode_frames(original, enhanced, fps, count, pending, budget, args.mix)
                lengths = jpeg_lengths(pending)
                if len(lengths) != count:
                    raise RuntimeError(f"{name}: zgubione klatki od {first}")
                os.replace(pending, part)
                print(f"{name}: {first + count}/{frames}, GPU {timer.read_text().strip()} s, q{quality}",
                      flush=True)
            finally:
                shutil.rmtree(work)
        if not 0 < len(lengths) <= frames - first:
            raise RuntimeError(f"{part}: nieprawidłowa długość zapisanej porcji")
        first += len(lengths)
        parts.append((part, lengths))

    video_part = video.with_suffix(".mjpg.part")
    sound_part = sound.with_suffix(".wav.part")
    idx_part = idx.with_suffix(".idx.part")
    position = 0
    with video_part.open("wb") as stream, idx_part.open("w") as index:
        index.write(f"{float(fps):g}\n0\n")
        for part, lengths in parts:
            with part.open("rb") as batch:
                shutil.copyfileobj(batch, stream, length=1 << 20)
            for size in lengths:
                position += size
                index.write(f"{position}\n")
    subprocess.run([*FFMPEG, "-i", source, "-map", f"0:a:{args.track}", "-c:a", "pcm_s16le",
                    "-ar", "44100", "-ac", "2", "-f", "wav", sound_part], check=True)
    # An index is the ready marker for the reader, even during replacement.
    idx.unlink(missing_ok=True)
    os.replace(video_part, video)
    os.replace(sound_part, sound)
    os.replace(idx_part, idx)
    for part, _ in parts:
        part.unlink()
    print(f"{name}: {frames} klatek, {fps} fps, {position >> 20} MB", flush=True)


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
    p.add_argument("--out", type=Path, help="katalog filmu HD, poza domyślnym Film")
    p.add_argument("--hd-tool", type=Path, help="przenośny realesrgan-ncnn-vulkan")
    p.add_argument("--model", choices=HD_MODELS, default="realesr-animevideov3")
    p.add_argument("--mix", type=float, default=0.75, help="udział modelu, reszta Lanczos")
    p.add_argument("--chunk-frames", type=int, default=150)
    p.add_argument("--reference", type=Path, help="indeksy 720p do kontroli rozmiaru")
    p.add_argument("--slot", type=Path, help="ścieżka do Runs/ue-slot.sh")
    args = p.parse_args()
    root = Path(__file__).resolve().parent.parent
    base = Path(os.environ.get("RB_BASE") or root / "Private")
    host = Path(os.environ.get("RB_HOST") or "/nonexistent")
    if not (host / ".ashen-l00-sandbox").is_file():
        sys.exit("Brak kopii gry ze znacznikiem .ashen-l00-sandbox (RB_HOST).")
    media = {f.stem.lower(): f for f in (host / "game/mm/media").glob("*.bik")}
    if args.hd_tool:
        if not all((args.out, args.reference, args.slot)) or not 1 <= args.chunk_frames <= 3000:
            p.error("HD wymaga --out, --reference, --slot i 1–3000 klatek na porcję")
        if not 0 < args.mix <= 1:
            p.error("--mix musi należeć do (0, 1]")
        args.hd_tool = args.hd_tool.resolve(strict=True)
        if not os.access(args.hd_tool, os.X_OK):
            p.error(f"Brak prawa uruchomienia: {args.hd_tool}")
        model_file = args.model
        if model_file == "realesr-animevideov3":
            model_file += "-x2"
        model_path = args.hd_tool.parent / "models" / model_file
        args.tool_hashes = []
        for path in (args.hd_tool, model_path.with_suffix(".bin"), model_path.with_suffix(".param")):
            with path.open("rb") as stream:
                args.tool_hashes.append(hashlib.file_digest(stream, "sha256").hexdigest())
        args.slot = args.slot.resolve(strict=True)
        args.out = args.out.resolve()
        if args.out in (args.reference.resolve(), (base / "Film").resolve()):
            p.error("--out musi wskazywać osobny katalog HD")
        if args.out.is_relative_to(host.resolve()):
            p.error("--out musi leżeć poza RB_HOST")
        for name in args.names or FILMS:
            key = name.lower()
            if key not in media:
                p.error(f"Brak filmu: {name}")
            hd_film(media[key], args.out, key, args)
        return
    if args.out:
        p.error("--out wymaga --hd-tool")
    films, tunes = base / "Film", base / "Music"
    films.mkdir(parents=True, exist_ok=True)
    tunes.mkdir(parents=True, exist_ok=True)
    if args.force or not (tunes / "menu.wav").is_file():
        music(host, tunes)
    for name in args.names or FILMS:
        key = name.lower()
        if key not in media:
            print("Brak filmu:", name, file=sys.stderr)
        elif args.force or not (films / (key + ".idx")).is_file():
            film(media[key], films, key, args.track)


if __name__ == "__main__":
    main()
