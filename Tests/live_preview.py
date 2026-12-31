"""Best-effort local preview of this process's Gamescope stream on Wayland."""
import json
import os
import sys
import re
import shutil
import subprocess
import time

_STREAM = re.compile(r'stream available on node ID:\s*(\d+)')
_DETECTION_WINDOW = 15.0
_STREAM_RETRY = 2.0
_LOG_HEAD_LIMIT = 256 * 1024
_POLL_INTERVAL = 0.1


def _node_for(log_text, dump_text, gamescope_pid):
    """Return this Gamescope stream's serial, or None for unrelated/incomplete nodes."""
    if not isinstance(log_text, str):
        return None
    match = _STREAM.search(log_text)
    if not match:
        return None
    try:
        data = json.loads(dump_text)
    except (TypeError, ValueError):
        return None
    nodes = data if isinstance(data, list) else [data]
    try:
        wanted = int(match.group(1))
    except (TypeError, ValueError):
        return None
    for node in nodes:
        if not isinstance(node, dict) or node.get('id') != wanted:
            continue
        info = node.get('info')
        if not isinstance(info, dict):
            return None
        props = info.get('props')
        if not isinstance(props, dict):
            return None
        if props.get('node.name') != 'gamescope' or props.get('media.class') != 'Video/Source':
            return None
        owner = props.get('application.process.id')
        if owner is not None:
            try:
                if int(owner) != gamescope_pid:
                    return None
            except (TypeError, ValueError):
                return None
        serial = props.get('object.serial')
        return str(serial) if serial is not None else None
    return None


def _preview_command(serial):
    return ['gst-launch-1.0', '-q', 'pipewiresrc', f'target-object={serial}', '!',
            'queue', 'leaky=downstream', 'max-size-buffers=2', '!', 'videoconvert', '!',
            'videoscale', '!', 'video/x-raw,width=960,height=540', '!',
            'waylandsink', 'sync=false']


def run_gamescope(command, env, output):
    """Run Gamescope; optional preview startup or shutdown never affects its result."""
    game = subprocess.Popen(command, env=env, stdout=output, stderr=subprocess.STDOUT)
    preview = None
    try:
        enabled = env.get('RB_PREVIEW') != '0' and bool(env.get('WAYLAND_DISPLAY'))
        tools_ready = enabled and all(shutil.which(name) for name in ('pw-dump', 'gst-launch-1.0'))
        if tools_ready:
            detect_until = time.monotonic() + _DETECTION_WINDOW
            stream_until = None
            while time.monotonic() < detect_until:
                try:
                    returncode = game.wait(timeout=_POLL_INTERVAL)
                    return subprocess.CompletedProcess(command, returncode)
                except subprocess.TimeoutExpired:
                    pass
                try:
                    with open(output.name, 'r', errors='replace') as handle:
                        log_head = handle.read(_LOG_HEAD_LIMIT)
                except (OSError, ValueError):
                    # Preview is optional. An unreadable log disables it.
                    break
                match = _STREAM.search(log_head)
                if not match:
                    continue
                if stream_until is None:
                    stream_until = time.monotonic() + _STREAM_RETRY
                try:
                    dumped = subprocess.run(['pw-dump', match.group(1)], capture_output=True,
                                             text=True, timeout=.4, check=False)
                except (OSError, subprocess.SubprocessError):
                    # Preview is optional. A missing PipeWire utility is harmless.
                    break
                serial = _node_for(log_head, dumped.stdout, game.pid) if dumped.returncode == 0 else None
                if serial:
                    try:
                        preview = subprocess.Popen(_preview_command(serial), env=env,
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except (OSError, ValueError, subprocess.SubprocessError):
                        # Preview is optional. A failed player never affects the game.
                        preview = None
                    break
                if time.monotonic() >= stream_until:
                    break
        returncode = game.wait()
        return subprocess.CompletedProcess(command, returncode)
    finally:
        if preview is not None and preview.poll() is None:
            preview.terminate()
            try:
                preview.wait(timeout=1)
            except subprocess.TimeoutExpired:
                preview.kill()
                preview.wait()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 3 or args[1] != '--':
        print('Użycie: live_preview.py LOG -- PROGRAM [ARG ...]', file=sys.stderr)
        return 2
    log_path, _, command = args[0], args[1], args[2:]
    try:
        with open(log_path, 'w') as output:
            result = run_gamescope(command, os.environ.copy(), output)
    except OSError as error:
        print(f'Nie można uruchomić polecenia lub otworzyć logu: {error}', file=sys.stderr)
        return 127
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())

