"""Samples the Source process from /proc, to explain picture stalls afterwards.

Every 25 ms one CSV row: what the main thread of mm.exe did (state, CPU time,
run queue wait, kernel wait channel), CPU time of the whole process, major page
faults and I/O. mono_ns is the clock of relay_ns in timing.csv. Read only;
costs five small /proc reads per row. RB_STALL=0 switches it off.
RB_LOAD_PERF=1 independently enables perf during Source loading only.
"""
import os
import threading
import time

HEAD = "mono_ns,state,main_cpu_ns,main_wait_ns,all_cpu_ticks,majflt,rchar,syscw,read_bytes,write_bytes,wchan\n"
NAME = "mm.exe"


def find():
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                with open(f"/proc/{pid}/comm") as f:
                    if f.read().strip().lower() == NAME:
                        return int(pid)
            except OSError:
                pass
    return 0


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def row(pid):
    """One CSV row, or '' when the process is gone."""
    main = read(f"/proc/{pid}/task/{pid}/stat").rsplit(")", 1)
    whole = read(f"/proc/{pid}/stat").rsplit(")", 1)
    if len(main) < 2 or len(whole) < 2:
        return ""
    whole = whole[1].split()
    sched = read(f"/proc/{pid}/task/{pid}/schedstat").split()[:2] or ["", ""]
    io = dict(line.split(": ", 1) for line in read(f"/proc/{pid}/io").splitlines())
    values = [time.monotonic_ns(), main[1].split()[0], sched[0], sched[1],
              int(whole[11]) + int(whole[12]), whole[9],
              *(io.get(k, "") for k in ("rchar", "syscw", "read_bytes", "write_bytes")),
              read(f"/proc/{pid}/task/{pid}/wchan")]
    return ",".join(map(str, values)) + "\n"


def run(path, stop):
    pid = 0
    with open(path, "w") as out:
        out.write(HEAD)
        flushed = time.monotonic()
        while not stop.is_set():
            if not pid:
                pid = find()
                if not pid:
                    stop.wait(.5)
                    continue
            line = row(pid)
            if not line:
                pid = 0
                continue
            out.write(line)
            if time.monotonic() - flushed > 1:
                out.flush()
                flushed = time.monotonic()
            stop.wait(.025)


def start(path):
    """Daemon thread; a failure here never reaches the recorder."""
    if os.getenv("RB_STALL") == "0":
        return None

    def guarded():
        try:
            run(path, stop)
        except Exception as e:
            print("STALL sampler disabled:", type(e).__name__, flush=True)

    stop = threading.Event()
    threading.Thread(target=guarded, daemon=True).start()
    return stop


def _perf_loop(session, run_id, state, stop, executable, launch_pid):
    """Keep process creation and profile finalisation off the input thread."""
    import signal
    import subprocess
    from film import _ancestry

    number = 0
    while not stop.is_set():
        if state() != "loading":
            stop.wait(.05)
            continue
        if launch_pid not in _ancestry(os.getpid()):
            return
        pid = find()
        if not pid or launch_pid not in _ancestry(pid):
            stop.wait(.25)
            continue
        number += 1
        output = session / f"perf-load-{run_id}-{number}.data"
        with output.with_suffix(".log").open("w") as log:
            if stop.is_set() or state() != "loading":
                continue
            proc = subprocess.Popen(
                [executable, "record", "-F", "99", "-g", "--no-inherit", "-p", str(pid),
                 "-o", str(output)], stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            try:
                while state() == "loading" and not stop.wait(.025):
                    if proc.poll() is not None:
                        print("LOAD PERF ended early, see", log.name, flush=True)
                        return
            finally:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


def start_perf(session, run_id, state):
    """Optional profiling, only for this marked host's own launch tree."""
    if os.getenv("RB_LOAD_PERF") != "1":
        return
    import atexit
    import shutil
    from pathlib import Path
    from film import MARKER

    stop = threading.Event()

    def guarded():
        try:
            executable = shutil.which("perf")
            pid = int(os.getenv("RB_LAUNCH_PID") or 0)
            host = os.getenv("RB_HOST")
            if not executable or pid <= 1 or not host or not (Path(host) / MARKER).is_file():
                print("LOAD PERF disabled: missing perf or marked host launch", flush=True)
                return
            _perf_loop(session, run_id, state, stop, executable, pid)
        except Exception as e:
            print("LOAD PERF disabled:", e, flush=True)

    worker = threading.Thread(target=guarded, daemon=True)

    def finish():
        stop.set()
        worker.join(timeout=3)

    worker.start()
    atexit.register(finish)
