#!/usr/bin/env python3
"""Offline replay validator comparing AR04 arena gate flags against raw RB01 func_door.

Accepts one or more marked ``RB_HOST/runs/verify_*`` directories containing
``frames.bin`` and ``map.csv``. Reads frames via ``replay.frames`` and
re-encodes live packets with ``Bridge.campaign.Campaign.encode_live``.
"""
from __future__ import annotations

import argparse
import math
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))

from campaign import Campaign  # noqa: E402
from replay import frames as replay_frames  # noqa: E402

# AR04 wire layout: 12-byte AR04 prefix + AR03 payload (flags uint32 at offset 60).
FLAGS_OFFSET = 72
GATE_PRESENT_BIT = 1 << 4
GATE_LIFT_MASK = 0xFF00
GATE_LIFT_SHIFT = 8

# Independent raw func_door geometry for L00 arena gate (door05.door).
DOOR_CLASS = "func_door"
DOOR_XY = (1408.0, 120.0)
DOOR_XY_TOL = 1.0
DOOR_CLOSED_Z = -296.5
DOOR_OPEN_Z = -112.5
DOOR_Z_TOL = 0.05
DOOR_TRAVEL = DOOR_OPEN_Z - DOOR_CLOSED_Z

MAPS = {
    "l00": b"RB01",
    "l01_a": b"RB1A",
}

MAX_MISMATCHES_SHOWN = 5


@dataclass
class RunSummary:
    path: Path
    total_frames: int = 0
    encoded_samples: int = 0
    skipped_no_camera: int = 0
    skipped_no_packet: int = 0
    door_samples: int = 0
    ambiguous_samples: int = 0
    out_of_range_samples: int = 0
    closed_samples: int = 0
    moving_samples: int = 0
    open_samples: int = 0
    returning_samples: int = 0
    mismatches: int = 0
    mismatch_examples: list[str] = field(default_factory=list)
    identities: dict[tuple[int, int], int] = field(default_factory=dict)
    min_z: float | None = None
    max_z: float | None = None
    first_frame_t: int | None = None
    last_frame_t: int | None = None
    first_door_t: int | None = None
    last_door_t: int | None = None
    first_closed: tuple[int, int, float] | None = None
    first_moving: tuple[int, int, float] | None = None
    first_open: tuple[int, int, float] | None = None
    first_returning: tuple[int, int, float] | None = None
    returned_closed: tuple[int, int, float] | None = None
    actual_open: bool = False
    actual_close: bool = False


def _raw_func_doors(objects: dict) -> list[tuple[int, int, float]]:
    """Independently extract func_door entities matching XY (1408, 120)."""
    hits: list[tuple[int, int, float]] = []
    for entity_id, raw in objects.items():
        if not isinstance(entity_id, int) or isinstance(entity_id, bool):
            continue
        if not isinstance(raw, (tuple, list)) or len(raw) != 6:
            continue
        serial, classname, pos = raw[0], raw[1], raw[2]
        if not isinstance(serial, int) or isinstance(serial, bool):
            continue
        if classname != DOOR_CLASS:
            continue
        try:
            x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
        except (TypeError, ValueError, IndexError):
            continue
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            continue
        if abs(x - DOOR_XY[0]) <= DOOR_XY_TOL and abs(y - DOOR_XY[1]) <= DOOR_XY_TOL:
            hits.append((entity_id, serial, z))
    return hits


def _expected_flags(level_key: str, hits: list[tuple[int, int, float]]) -> tuple[bool, int, str]:
    """Return (present, lift, status) expected for AR04 flags at offset 72."""
    if level_key != "l00":
        return False, 0, "wrong_map"
    if not hits:
        return False, 0, "missing"
    if len(hits) > 1:
        return False, 0, "ambiguous"
    _, _, z = hits[0]
    if not (DOOR_CLOSED_Z - DOOR_Z_TOL <= z <= DOOR_OPEN_Z + DOOR_Z_TOL):
        return False, 0, "out_of_range"
    dz = max(0.0, min(DOOR_TRAVEL, z - DOOR_CLOSED_Z))
    return True, int(round(dz)), "ok"


def _fmt_ts(sample: tuple[int, int, float] | None, origin_t: int | None) -> str:
    if sample is None:
        return "none"
    t, q, z = sample
    if origin_t is None:
        return f"t={t} q={q} z={z:.2f}"
    dt = (t - origin_t) / 1e9
    return f"t={t} (+{dt:.3f}s) q={q} z={z:.2f}"


def replay_run(run_dir: Path) -> RunSummary:
    if not run_dir.is_dir():
        raise FileNotFoundError(f"Run directory not found: {run_dir}")
    for name in ("frames.bin", "map.csv"):
        if not (run_dir / name).is_file():
            raise FileNotFoundError(f"Missing {name} in {run_dir}")

    summary = RunSummary(path=run_dir)
    campaign = Campaign()
    current_level: str | None = None
    prev_z: float | None = None
    prev_phase: str | None = None

    for t, q, level, obj in replay_frames(run_dir):
        summary.total_frames += 1
        if summary.first_frame_t is None:
            summary.first_frame_t = t
        summary.last_frame_t = t

        level_key = level.strip().rstrip(":").lower()
        if level_key != current_level:
            campaign.event(f"Spawn Server {level_key}".encode(), t)
            current_level = level_key
            prev_z = None
            prev_phase = None

        raw_magic = MAPS.get(level_key)
        if raw_magic is None:
            summary.skipped_no_packet += 1
            continue

        if 0 not in obj:
            summary.skipped_no_camera += 1
            continue
        cam = obj[0]
        getpos = tuple(cam[2]) + tuple(cam[3])
        packet = campaign.encode_live(t, q, q * 16, obj, raw_magic, getpos, t, t)
        if packet is None:
            summary.skipped_no_packet += 1
            continue

        summary.encoded_samples += 1
        hits = _raw_func_doors(obj)
        exp_present, exp_lift, status = _expected_flags(level_key, hits)

        if status == "ambiguous":
            summary.ambiguous_samples += 1
        elif status == "out_of_range":
            summary.out_of_range_samples += 1

        flags = struct.unpack_from("<I", packet, FLAGS_OFFSET)[0]
        act_present = bool(flags & GATE_PRESENT_BIT)
        act_lift = (flags & GATE_LIFT_MASK) >> GATE_LIFT_SHIFT

        if (act_present, act_lift) != (exp_present, exp_lift):
            summary.mismatches += 1
            if len(summary.mismatch_examples) < MAX_MISMATCHES_SHOWN:
                summary.mismatch_examples.append(
                    f"q={q} t={t} level={level} status={status} "
                    f"expected=({exp_present},{exp_lift}) actual=({act_present},{act_lift}) hits={hits}"
                )

        if status == "ok":
            eid, serial, z = hits[0]
            summary.door_samples += 1
            summary.identities[(eid, serial)] = summary.identities.get((eid, serial), 0) + 1
            summary.min_z = z if summary.min_z is None else min(summary.min_z, z)
            summary.max_z = z if summary.max_z is None else max(summary.max_z, z)
            if summary.first_door_t is None:
                summary.first_door_t = t
            summary.last_door_t = t

            if abs(z - DOOR_CLOSED_Z) <= DOOR_Z_TOL:
                phase = "closed"
                summary.closed_samples += 1
                if summary.first_closed is None:
                    summary.first_closed = (t, q, z)
                if summary.first_open is not None and summary.returned_closed is None:
                    summary.returned_closed = (t, q, z)
                    summary.actual_close = True
            elif abs(z - DOOR_OPEN_Z) <= DOOR_Z_TOL:
                phase = "open"
                summary.open_samples += 1
                if summary.first_open is None:
                    summary.first_open = (t, q, z)
                if summary.first_closed is not None:
                    summary.actual_open = True
            else:
                if prev_z is not None and z < prev_z - 1e-6:
                    phase = "returning"
                elif prev_z is not None and z > prev_z + 1e-6:
                    phase = "moving"
                elif prev_phase in ("moving", "returning"):
                    phase = prev_phase
                else:
                    phase = "moving"

                if phase == "returning":
                    summary.returning_samples += 1
                    if summary.first_returning is None:
                        summary.first_returning = (t, q, z)
                else:
                    summary.moving_samples += 1
                    if summary.first_moving is None:
                        summary.first_moving = (t, q, z)

            prev_z = z
            prev_phase = phase
        else:
            prev_z = None
            prev_phase = None

    return summary


def validate_summary(summary: RunSummary, require_close: bool) -> list[str]:
    errors: list[str] = []
    if summary.encoded_samples == 0:
        errors.append("no encoded AR04 samples")
    if summary.door_samples == 0:
        errors.append("no matching func_door samples")
    if summary.mismatches > 0:
        errors.append(f"{summary.mismatches} AR04 flag mismatches")
    if not summary.actual_open:
        errors.append("missing actual opening (closed -> open)")
    if require_close and not summary.actual_close:
        errors.append("missing actual close/return (open -> closed)")
    return errors


def print_summary(summary: RunSummary, errors: list[str]) -> None:
    origin = summary.first_frame_t
    print(f"RUN {summary.path}")
    print(
        f"  frames={summary.total_frames} encoded={summary.encoded_samples} "
        f"skipped_no_camera={summary.skipped_no_camera} skipped_no_packet={summary.skipped_no_packet}"
    )
    print(
        f"  door_samples={summary.door_samples} ambiguous={summary.ambiguous_samples} "
        f"out_of_range={summary.out_of_range_samples} mismatches={summary.mismatches}"
    )
    print(
        f"  states: closed={summary.closed_samples} moving={summary.moving_samples} "
        f"open={summary.open_samples} returning={summary.returning_samples}"
    )
    if summary.identities:
        ids_str = ", ".join(f"(id={eid}, serial={ser}): {cnt}" for (eid, ser), cnt in sorted(summary.identities.items()))
    else:
        ids_str = "none"
    print(f"  ids_serials: {ids_str}")
    if summary.min_z is not None and summary.max_z is not None:
        print(f"  z_range: [{summary.min_z:.2f}, {summary.max_z:.2f}]")
    print(f"  first_closed:    {_fmt_ts(summary.first_closed, origin)}")
    print(f"  first_moving:    {_fmt_ts(summary.first_moving, origin)}")
    print(f"  first_open:      {_fmt_ts(summary.first_open, origin)}")
    print(f"  first_returning: {_fmt_ts(summary.first_returning, origin)}")
    print(f"  returned_closed: {_fmt_ts(summary.returned_closed, origin)}")
    print(f"  actual_open={summary.actual_open} actual_close={summary.actual_close}")
    for msg in summary.mismatch_examples:
        print(f"  MISMATCH {msg}")
    if errors:
        print(f"  RESULT FAIL: {'; '.join(errors)}")
    else:
        print("  RESULT PASS")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Replay marked RB_HOST/runs/verify_* recordings and validate AR04 arena gate flags."
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="Paths to marked RB_HOST/runs/verify_* directories containing frames.bin and map.csv",
    )
    parser.add_argument(
        "--require-close",
        action="store_true",
        help="Fail if the gate does not actually return to closed after opening",
    )
    args = parser.parse_args(argv)

    failed = False
    for path in args.paths:
        try:
            summary = replay_run(path)
        except Exception as exc:
            print(f"RUN {path}\n  RESULT FAIL: {exc}")
            failed = True
            continue
        errors = validate_summary(summary, args.require_close)
        print_summary(summary, errors)
        if errors:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
