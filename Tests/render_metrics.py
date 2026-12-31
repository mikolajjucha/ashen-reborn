"""Lokalne metryki renderowania: próbkowanie GPU albo podsumowanie timing.csv.

Tryb GPU (``--seconds N``) woła ``nvidia-smi`` i raportuje znacznik czasu,
całkowitą pamięć GPU zajętą (MiB) i wykorzystanie GPU (%). To jest całe GPU,
nie wartości per-proces: ``memory.used`` i ``utilization.gpu`` liczą wszystkie
procesy na urządzeniu, więc wyniku nie wolno przypisywać samemu rendererowi.

Tryb timing (``--timing-csv PLIK``) czyta kolumny ``q,relay_ns,apply_ns,
backbuffer_ns`` i liczy medianę/p95 (interpolacja liniowa) w ms: odstępów
między kolejnymi gotowymi buforami (różnice ``backbuffer_ns`` w kolejności
``q``; to nie jest FPS) oraz osobno relay→bufor, a także relay→apply
i apply→bufor. Z ``--replay`` obie statystyki od ``relay_ns`` są pomijane
(archiwalny zegar relay może dawać fałszywe wartości); apply→bufor
i odstępy zostają. Wiersze wadliwe (złe pola, ujemne czasy, relay>apply>
backbuffer, duplikat ``q``) są wykluczane z serii i raportowane; braki
w kolejności ``q`` też są raportowane. Pomiar do bufora nie obejmuje
wyświetlacza. Wyjście: 0 = czysto, 1 = wady/brak danych, 2 = błąd wywołania.
"""
import argparse
import csv
import io
import subprocess
import sys
import time
from pathlib import Path

TIMING_COLUMNS = ["q", "relay_ns", "apply_ns", "backbuffer_ns"]
GPU_SCOPE = "całe GPU (nie per-proces)"
GPU_QUERY = ["nvidia-smi", "--query-gpu=timestamp,memory.used,utilization.gpu",
             "--format=csv,noheader,nounits"]


def percentile(values, pct):
    """Percentyl z interpolacją liniową; None dla pustej listy."""
    if not values:
        return None
    ordered = sorted(values)
    rank = pct / 100 * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] * (1 - frac) + ordered[hi] * frac


def _stats(values):
    if not values:
        return None
    return (len(values), percentile(values, 50), percentile(values, 95))


def _stats_ms(values_ns):
    stats = _stats(values_ns)
    if stats is None:
        return None
    n, p50, p95 = stats
    return (n, p50 / 1e6, p95 / 1e6)


def _int_token(token):
    token = token.strip()
    for suffix in ("MiB", "%"):
        if token.endswith(suffix):
            token = token[:-len(suffix)].strip()
    return int(token)


def parse_gpu_csv(text):
    """Parsuje wyjście nvidia-smi; zwraca (próbki, błędy)."""
    samples, errors = [], []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        fields = [f.strip() for f in line.split(",")]
        if len(fields) != 3:
            errors.append(f"linia GPU {lineno}: oczekiwano 3 pól, jest {len(fields)}")
            continue
        try:
            samples.append((fields[0], _int_token(fields[1]), _int_token(fields[2])))
        except ValueError:
            errors.append(f"linia GPU {lineno}: nieparsowalna pamięć/wykorzystanie: {line.strip()!r}")
    return samples, errors


def summarize_gpu(samples, errors=0):
    memory = [s[1] for s in samples]
    util = [s[2] for s in samples]
    return {
        "scope": GPU_SCOPE,
        "n": len(samples),
        "errors": errors,
        "memory_mib": _stats(memory),
        "memory_max": max(memory) if memory else None,
        "util_pct": _stats(util),
        "util_max": max(util) if util else None,
    }


def _default_query():
    return subprocess.run(GPU_QUERY, capture_output=True, text=True,
                          timeout=10, check=True).stdout


def sample_gpu(seconds, interval=0.5, query_fn=None, monotonic=time.monotonic,
               sleep=time.sleep):
    """Próbkuje przez ``seconds``; zwraca (próbki, lista błędów)."""
    if seconds <= 0:
        raise ValueError("--seconds musi być > 0")
    if interval <= 0:
        raise ValueError("--interval musi być > 0")
    query_fn = query_fn or _default_query
    samples, errors = [], []
    end = monotonic() + seconds
    while True:
        try:
            found, bad = parse_gpu_csv(query_fn())
            samples.extend(found)
            errors.extend(bad)
        except Exception as exc:  # nvidia-smi niedostępna/timeout: błąd próbki
            errors.append(f"błąd próbki GPU: {exc}")
        remaining = end - monotonic()
        if remaining <= 0:
            break
        sleep(min(interval, remaining))
    return samples, errors


def parse_timing(text):
    """Parsuje timing.csv; wadliwe wiersze trafiają do defects, nie do rows."""
    defects, rows = [], []
    seen_q, parsed_q = set(), set()
    n_data_rows = n_invalid = 0
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        return {"rows": [], "defects": ["pusty plik timing.csv"],
                "missing_ranges": [], "missing_count": 0,
                "n_data_rows": 0, "n_invalid_rows": 0}
    names = [c.strip().lstrip("\ufeff") for c in header]
    if any(c not in names for c in TIMING_COLUMNS):
        defects.append(f"brak wymaganych kolumn {TIMING_COLUMNS}, są {names}")
        return {"rows": [], "defects": defects, "missing_ranges": [],
                "missing_count": 0, "n_data_rows": 0, "n_invalid_rows": 0}
    index = {c: names.index(c) for c in TIMING_COLUMNS}
    for lineno, raw in enumerate(reader, 2):
        if not raw or all(not f.strip() for f in raw):
            continue
        n_data_rows += 1
        values = {}
        bad = None
        for col in TIMING_COLUMNS:
            token = raw[index[col]].strip() if index[col] < len(raw) else ""
            try:
                values[col] = int(token)
            except ValueError:
                bad = f"wiersz {lineno}: kolumna {col} nie jest liczbą całkowitą: {token!r}"
                break
            if col != "q" and values[col] < 0:
                bad = f"wiersz {lineno}: ujemny czas {col}={values[col]}"
                break
        if bad:
            defects.append(bad)
            n_invalid += 1
            continue
        parsed_q.add(values["q"])
        if values["q"] in seen_q:
            defects.append(f"wiersz {lineno}: duplikat q={values['q']}")
            n_invalid += 1
            continue
        seen_q.add(values["q"])
        if not values["relay_ns"] <= values["apply_ns"] <= values["backbuffer_ns"]:
            defects.append(
                f"wiersz {lineno} (q={values['q']}): relay>apply>backbuffer "
                f"({values['relay_ns']}, {values['apply_ns']}, {values['backbuffer_ns']})")
            n_invalid += 1
            continue
        rows.append(values)
    rows.sort(key=lambda r: r["q"])
    ranges = _missing_ranges(sorted(parsed_q))
    return {"rows": rows, "defects": defects,
            "missing_ranges": ranges,
            "missing_count": sum(b - a + 1 for a, b in ranges),
            "n_data_rows": n_data_rows, "n_invalid_rows": n_invalid}


def _missing_ranges(sorted_q):
    ranges = []
    for prev, cur in zip(sorted_q, sorted_q[1:]):
        if cur > prev + 1:
            ranges.append((prev + 1, cur - 1))
    return ranges


def summarize_timing(parsed, replay=False):
    rows = parsed["rows"]
    defects = list(parsed["defects"])
    intervals = []
    for prev, cur in zip(rows, rows[1:]):
        diff = cur["backbuffer_ns"] - prev["backbuffer_ns"]
        if diff <= 0:
            defects.append(
                f"nienarastający backbuffer_ns między q={prev['q']} a q={cur['q']}: {diff} ns")
        else:
            intervals.append(diff)
        if cur["relay_ns"] < prev["relay_ns"]:
            defects.append(
                f"cofający się relay_ns między q={prev['q']} a q={cur['q']}")
    return {
        "n": len(rows),
        "n_data_rows": parsed["n_data_rows"],
        "n_invalid_rows": parsed["n_invalid_rows"],
        "defects": defects,
        "missing_ranges": parsed["missing_ranges"],
        "missing_count": parsed["missing_count"],
        "buffer_intervals_ms": _stats_ms(intervals),
        "relay_to_backbuffer_ms": None if replay else _stats_ms(
            [r["backbuffer_ns"] - r["relay_ns"] for r in rows]),
        "relay_to_apply_ms": None if replay else _stats_ms(
            [r["apply_ns"] - r["relay_ns"] for r in rows]),
        "apply_to_backbuffer_ms": _stats_ms(
            [r["backbuffer_ns"] - r["apply_ns"] for r in rows]),
    }


def _fmt_stats(stats):
    if stats is None:
        return "brak danych"
    n, p50, p95 = stats
    return f"n={n} p50={p50:.3f} ms p95={p95:.3f} ms"


def _fmt_gpu_stats(stats):
    if stats is None:
        return "brak danych"
    n, p50, p95 = stats
    return f"n={n} p50={p50:.1f} p95={p95:.1f}"


def _gpu_csv_text(samples):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["timestamp", "memory_used_mib", "gpu_util_pct"])
    writer.writerows(samples)
    return out.getvalue()


def _gpu_summary_line(summary):
    return (f"{summary['scope']} • n={summary['n']} błędów={summary['errors']} • "
            f"pamięć MiB {_fmt_gpu_stats(summary['memory_mib'])} "
            f"max={summary['memory_max']} • wykorzystanie % "
            f"{_fmt_gpu_stats(summary['util_pct'])} max={summary['util_max']}")


def _run_gpu(args):
    try:
        samples, errors = sample_gpu(args.seconds, args.interval)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"błąd nvidia-smi: {exc}", file=sys.stderr)
        return 2
    summary = summarize_gpu(samples, len(errors))
    text = _gpu_csv_text(samples)
    if args.output:
        Path(args.output).write_text(text)
        print(_gpu_summary_line(summary))
    else:
        sys.stdout.write(text)
        print(_gpu_summary_line(summary), file=sys.stderr)
    for error in errors:
        print(f"wada: {error}", file=sys.stderr)
    return 0 if samples and not errors else 1


def _run_timing(args):
    try:
        text = sys.stdin.read() if args.timing_csv == "-" else Path(args.timing_csv).read_text()
    except OSError as exc:
        print(f"nie mogę wczytać timing.csv: {exc}", file=sys.stderr)
        return 2
    summary = summarize_timing(parse_timing(text), replay=args.replay)
    print(f"timing.csv • n={summary['n']} wierszy={summary['n_data_rows']} "
          f"wadliwych_wierszy={summary['n_invalid_rows']} "
          f"brak_q={summary['missing_count']}")
    print(f"odstępy gotowych buforów: {_fmt_stats(summary['buffer_intervals_ms'])} (odstęp, nie FPS)")
    if not args.replay:
        print(f"relay→bufor: {_fmt_stats(summary['relay_to_backbuffer_ms'])}")
        print(f"relay→apply: {_fmt_stats(summary['relay_to_apply_ms'])}")
    print(f"apply→bufor: {_fmt_stats(summary['apply_to_backbuffer_ms'])}")
    if summary["missing_ranges"]:
        shown = ", ".join(f"{a}" if a == b else f"{a}-{b}"
                           for a, b in summary["missing_ranges"][:10])
        print(f"brakujące q: {shown}")
    for defect in summary["defects"]:
        print(f"wada: {defect}")
    clean = summary["n"] > 0 and not summary["defects"] and summary["missing_count"] == 0
    return 0 if clean else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Próbkowanie nvidia-smi (całe GPU) albo podsumowanie timing.csv")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--seconds", type=float,
                      help="próbuj nvidia-smi przez tyle sekund")
    mode.add_argument("--timing-csv", metavar="PLIK",
                      help="podsumuj timing.csv (q,relay_ns,apply_ns,backbuffer_ns); - = stdin")
    parser.add_argument("--replay", action="store_true",
                        help="tylko z --timing-csv: pomiń statystyki od relay_ns "
                             "(archiwalny zegar), zachowaj apply→bufor i odstępy")
    parser.add_argument("--interval", type=float, default=0.5,
                        help="odstęp próbek GPU w s (domyślnie 0.5)")
    parser.add_argument("--output", metavar="PLIK",
                        help="zapisz CSV próbek GPU do pliku zamiast na stdout")
    args = parser.parse_args(argv)
    if args.seconds is not None and args.seconds <= 0:
        parser.error("--seconds musi być > 0")
    if args.interval <= 0:
        parser.error("--interval musi być > 0")
    if args.timing_csv is not None and args.output:
        parser.error("--output działa tylko w trybie --seconds")
    if args.replay and args.timing_csv is None:
        parser.error("--replay działa tylko z --timing-csv")
    return _run_timing(args) if args.timing_csv is not None else _run_gpu(args)


if __name__ == "__main__":
    sys.exit(main())
