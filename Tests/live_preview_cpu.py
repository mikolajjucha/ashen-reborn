"""Synthetic CPU-only checks for the optional Gamescope live preview."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import live_preview


def _gamescope_node(pid=42, serial=908, node_id=135):
    return {'id': node_id, 'info': {'props': {
        'node.name': 'gamescope', 'media.class': 'Video/Source',
        'application.process.id': pid, 'object.serial': serial}}}


class _Dump:
    def __init__(self, returncode=0, stdout=''):
        self.returncode = returncode
        self.stdout = stdout


class PreviewTests(unittest.TestCase):
    def test_selects_only_announced_gamescope_source_and_uses_serial(self):
        node = {'id': 135, 'info': {'props': {
            'node.name': 'gamescope', 'media.class': 'Video/Source',
            'application.process.id': 42, 'object.serial': 908}}}
        self.assertEqual(live_preview._node_for(
            'stream available on node ID: 135', json.dumps([node]), 42), '908')
        self.assertIsNone(live_preview._node_for(
            'unrelated log', json.dumps([node]), 42))
        node['info']['props']['application.process.id'] = 43
        self.assertIsNone(live_preview._node_for(
            'stream available on node ID: 135', json.dumps([node]), 42))

    def test_preview_pipeline_is_read_only_desktop_sink(self):
        command = live_preview._preview_command('908')
        self.assertIn('target-object=908', command)
        self.assertIn('waylandsink', command)
        self.assertNotIn('ximagesink', command)

    def test_disabled_preview_keeps_gamescope_return_code(self):
        class Game:
            pid = 42
            def wait(self, timeout=None):
                return 7

        with patch.object(live_preview.subprocess, 'Popen', return_value=Game()) as popen:
            result = live_preview.run_gamescope(['gamescope'],
                                                {'RB_PREVIEW': '0', 'WAYLAND_DISPLAY': 'wayland-0'},
                                                type('Output', (), {'name': '/missing/log'})())
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.args, ['gamescope'])
        self.assertEqual(result.returncode, 7)
        popen.assert_called_once()

    def test_disabled_preview_uses_single_blocking_wait(self):
        class Game:
            pid = 42
            def __init__(self):
                self.timeouts = []
            def wait(self, timeout=None):
                self.timeouts.append(timeout)
                return 7

        game = Game()
        with patch.object(live_preview.subprocess, 'Popen', return_value=game) as popen:
            result = live_preview.run_gamescope(['gamescope'],
                                                {'RB_PREVIEW': '0', 'WAYLAND_DISPLAY': 'wayland-0'},
                                                type('Output', (), {'name': '/missing/log'})())
        self.assertEqual(result.returncode, 7)
        popen.assert_called_once()
        self.assertEqual(game.timeouts, [None])

    def test_preview_starts_from_fresh_log_and_is_cleaned_up(self):
        class Game:
            pid = 42
            def __init__(self, output):
                self.output = output
                self.calls = 0
            def wait(self, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    self.output.write('stream available on node ID: 135\n')
                    self.output.flush()
                    raise subprocess.TimeoutExpired('gamescope', timeout)
                return 0

        class Preview:
            def __init__(self):
                self.stopped = False
            def poll(self):
                return None if not self.stopped else 0
            def terminate(self):
                self.stopped = True
            def wait(self, timeout=None):
                return 0

        node = {'id': 135, 'info': {'props': {
            'node.name': 'gamescope', 'media.class': 'Video/Source',
            'application.process.id': 42, 'object.serial': 908}}}
        preview = Preview()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'fresh.log'
            with path.open('w+') as output:
                game = Game(output)
                with (patch.object(live_preview.subprocess, 'Popen',
                                   side_effect=[game, preview]) as popen,
                      patch.object(live_preview.subprocess, 'run',
                                   return_value=type('Dump', (), {
                                       'returncode': 0, 'stdout': json.dumps([node])})()),
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool')):
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.args, ['gamescope'])
        self.assertEqual(popen.call_count, 2)
        self.assertIn('target-object=908', popen.call_args_list[1].args[0])
        self.assertTrue(preview.stopped)

    def test_real_subprocess_success_and_failure(self):
        for expected in (0, 9):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'game.log'
                with path.open('w+') as output:
                    result = live_preview.run_gamescope(
                        [sys.executable, '-c', f'import sys; sys.exit({expected})'],
                        {'RB_PREVIEW': '0'}, output)
                self.assertIsInstance(result, subprocess.CompletedProcess)
                self.assertEqual(result.returncode, expected)
                self.assertEqual(result.args[0], sys.executable)

    def test_cli_writes_log_and_preserves_child_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'cli.log')
            result = live_preview.main([path, '--', sys.executable, '-c',
                                        'print("cli child"); raise SystemExit(6)'])
            self.assertEqual(result, 6)
            self.assertEqual(Path(path).read_text().strip(), 'cli child')

    def test_missing_stream_stops_after_window_and_preserves_exit_code(self):
        class Game:
            pid = 42
            def __init__(self):
                self.polls = 0
                self.blocking = 0
            def wait(self, timeout=None):
                if timeout is None:
                    self.blocking += 1
                    return 11
                self.polls += 1
                raise subprocess.TimeoutExpired('gamescope', timeout)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'empty.log'
            path.write_text('gamescope starting, no stream yet\n')
            with path.open('r+') as output:
                game = Game()
                with (patch.object(live_preview.subprocess, 'Popen',
                                   return_value=game) as popen,
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool'),
                      patch.object(live_preview, '_DETECTION_WINDOW', 0.2)):
                    start = time.monotonic()
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
                    elapsed = time.monotonic() - start
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.args, ['gamescope'])
        self.assertEqual(result.returncode, 11)
        popen.assert_called_once()
        self.assertEqual(game.blocking, 1)
        self.assertGreaterEqual(game.polls, 1)
        self.assertLess(elapsed, 5.0)

    def test_invalid_pipewire_metadata_keeps_game_code(self):
        log_line = 'stream available on node ID: 135\n'
        bad_dumps = [
            'not json at all', '', '5',
            '{"id": 135}',
            json.dumps([{'id': 999, 'info': {'props': {
                'node.name': 'gamescope', 'media.class': 'Video/Source',
                'application.process.id': 42, 'object.serial': 908}}}]),
            json.dumps([{'id': 135, 'info': {'props': {
                'node.name': 'other', 'media.class': 'Video/Source',
                'application.process.id': 42, 'object.serial': 908}}}]),
            json.dumps([{'id': 135, 'info': 'bogus'}]),
            json.dumps([{'id': 135, 'info': {'props': 'bogus'}}]),
            json.dumps([{'id': 135, 'info': {'props': {
                'node.name': 'gamescope', 'media.class': 'Video/Source',
                'application.process.id': 'bogus', 'object.serial': 908}}}]),
            json.dumps([{'id': 135, 'info': {'props': {
                'node.name': 'gamescope', 'media.class': 'Video/Source',
                'application.process.id': 42}}}]),
            None,
        ]

        def run_once(run_result=None, run_error=None):
            class Game:
                pid = 42
                def __init__(self):
                    self.calls = 0
                def wait(self, timeout=None):
                    self.calls += 1
                    if self.calls == 1:
                        raise subprocess.TimeoutExpired('gamescope', timeout)
                    return 9

            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'stream.log'
                path.write_text(log_line)
                with path.open('r+') as output:
                    game = Game()
                    if run_error is not None:
                        run_patch = patch.object(live_preview.subprocess, 'run',
                                                 side_effect=run_error)
                    else:
                        run_patch = patch.object(live_preview.subprocess, 'run',
                                                 return_value=run_result)
                    with (patch.object(live_preview.subprocess, 'Popen',
                                       return_value=game) as popen,
                          run_patch,
                          patch.object(live_preview.shutil, 'which', return_value='/bin/tool'),
                          patch.object(live_preview, '_STREAM_RETRY', 0),
                          patch.object(live_preview, '_DETECTION_WINDOW', 2.0)):
                        result = live_preview.run_gamescope(
                            ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
            return result, popen

        for bad in bad_dumps:
            with self.subTest(dump=repr(bad)[:60]):
                result, popen = run_once(run_result=_Dump(0, bad))
                self.assertIsInstance(result, subprocess.CompletedProcess)
                self.assertEqual(result.returncode, 9)
                popen.assert_called_once()
        with self.subTest(dump='pw-dump exit 1'):
            result, popen = run_once(run_result=_Dump(1, ''))
            self.assertEqual(result.returncode, 9)
            popen.assert_called_once()
        for failure in (OSError('no pw-dump'),
                        subprocess.TimeoutExpired('pw-dump', 0.4),
                        subprocess.SubprocessError('pw-dump failed')):
            with self.subTest(failure=repr(failure)[:60]):
                result, popen = run_once(run_error=failure)
                self.assertEqual(result.returncode, 9)
                popen.assert_called_once()

    def test_node_for_rejects_malformed_metadata_without_raising(self):
        log = 'stream available on node ID: 135'
        malformed = [
            'not json', '', '5', 'null', '{"id": 135}',
            json.dumps([{'id': 135}]),
            json.dumps([{'id': 135, 'info': None}]),
            json.dumps([{'id': 135, 'info': {'props': None}}]),
            json.dumps([{'id': 135, 'info': {'props': []}}]),
            json.dumps([{'id': 135, 'info': {'props': {
                'node.name': 'gamescope', 'media.class': 'Video/Source',
                'application.process.id': {'nested': 'object'}, 'object.serial': 1}}}]),
            json.dumps([{'id': 135, 'info': {'props': {
                'node.name': 'gamescope', 'media.class': 'Video/Source',
                'application.process.id': 42}}}]),
            None, 5, ['not a dict'],
        ]
        for dump in malformed:
            with self.subTest(dump=repr(dump)[:60]):
                self.assertIsNone(live_preview._node_for(log, dump, 42))
        self.assertIsNone(live_preview._node_for(None, '[]', 42))
        self.assertIsNone(live_preview._node_for(
            b'stream available on node ID: 135', '[]', 42))
        self.assertEqual(live_preview._node_for(
            log, json.dumps([_gamescope_node()]), 42), '908')

    def test_preview_launch_failure_keeps_game_code(self):
        node = _gamescope_node()
        for error in (OSError('no gst'),
                      subprocess.SubprocessError('spawn failed')):
            with self.subTest(error=repr(error)[:60]):
                class Game:
                    pid = 42
                    def __init__(self):
                        self.calls = 0
                    def wait(self, timeout=None):
                        self.calls += 1
                        if self.calls == 1:
                            raise subprocess.TimeoutExpired('gamescope', timeout)
                        return 4

                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / 'stream.log'
                    path.write_text('stream available on node ID: 135\n')
                    with path.open('r+') as output:
                        game = Game()
                        with (patch.object(live_preview.subprocess, 'Popen',
                                           side_effect=[game, error]) as popen,
                              patch.object(live_preview.subprocess, 'run',
                                           return_value=_Dump(0, json.dumps([node]))),
                              patch.object(live_preview.shutil, 'which',
                                           return_value='/bin/tool')):
                            result = live_preview.run_gamescope(
                                ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
                self.assertIsInstance(result, subprocess.CompletedProcess)
                self.assertEqual(result.returncode, 4)
                self.assertEqual(popen.call_count, 2)

    def test_closed_preview_window_keeps_game_code(self):
        class Game:
            pid = 42
            def __init__(self):
                self.calls = 0
            def wait(self, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    raise subprocess.TimeoutExpired('gamescope', timeout)
                return 0

        class Preview:
            def __init__(self):
                self.terminated = False
            def poll(self):
                return 0
            def terminate(self):
                self.terminated = True
            def wait(self, timeout=None):
                raise AssertionError('exited preview must not be waited on')
            def kill(self):
                raise AssertionError('exited preview must not be killed')

        node = _gamescope_node()
        preview = Preview()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'stream.log'
            path.write_text('stream available on node ID: 135\n')
            with path.open('r+') as output:
                game = Game()
                with (patch.object(live_preview.subprocess, 'Popen',
                                   side_effect=[game, preview]) as popen,
                      patch.object(live_preview.subprocess, 'run',
                                   return_value=_Dump(0, json.dumps([node]))),
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool')):
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(popen.call_count, 2)
        self.assertFalse(preview.terminated)

    def test_hung_preview_is_killed_and_keeps_game_code(self):
        class Game:
            pid = 42
            def __init__(self):
                self.calls = 0
            def wait(self, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    raise subprocess.TimeoutExpired('gamescope', timeout)
                return 3

        class Preview:
            def __init__(self):
                self.terminated = False
                self.killed = False
                self.waits = 0
            def poll(self):
                return None
            def terminate(self):
                self.terminated = True
            def wait(self, timeout=None):
                self.waits += 1
                if self.waits == 1:
                    raise subprocess.TimeoutExpired('preview', timeout)
                return 0
            def kill(self):
                self.killed = True

        node = _gamescope_node()
        preview = Preview()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'stream.log'
            path.write_text('stream available on node ID: 135\n')
            with path.open('r+') as output:
                game = Game()
                with (patch.object(live_preview.subprocess, 'Popen',
                                   side_effect=[game, preview]),
                      patch.object(live_preview.subprocess, 'run',
                                   return_value=_Dump(0, json.dumps([node]))),
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool')):
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.returncode, 3)
        self.assertTrue(preview.terminated)
        self.assertTrue(preview.killed)

    def test_blocking_wait_after_preview_without_further_polls(self):
        class Game:
            pid = 42
            def __init__(self, output):
                self.output = output
                self.timeouts = []
            def wait(self, timeout=None):
                self.timeouts.append(timeout)
                if len(self.timeouts) == 1:
                    self.output.write('stream available on node ID: 135\n')
                    self.output.flush()
                    raise subprocess.TimeoutExpired('gamescope', timeout)
                return 5

        class Preview:
            def poll(self):
                return None
            def terminate(self):
                pass
            def wait(self, timeout=None):
                return 0

        node = _gamescope_node()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fresh.log'
            with path.open('w+') as output:
                game = Game(output)
                with (patch.object(live_preview.subprocess, 'Popen',
                                   side_effect=[game, Preview()]),
                      patch.object(live_preview.subprocess, 'run',
                                   return_value=_Dump(0, json.dumps([node]))),
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool')):
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.returncode, 5)
        self.assertEqual(game.timeouts[0], live_preview._POLL_INTERVAL)
        self.assertEqual(game.timeouts[1:], [None])

    def test_detection_reads_only_bounded_head(self):
        node = _gamescope_node()

        class Game:
            pid = 42
            def __init__(self):
                self.calls = 0
            def wait(self, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    raise subprocess.TimeoutExpired('gamescope', timeout)
                return 2

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'late.log'
            path.write_text('x' * 100 + '\nstream available on node ID: 135\n')
            with path.open('r+') as output:
                game = Game()
                with (patch.object(live_preview.subprocess, 'Popen',
                                   return_value=game) as popen,
                      patch.object(live_preview.subprocess, 'run',
                                   return_value=_Dump(0, json.dumps([node]))),
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool'),
                      patch.object(live_preview, '_LOG_HEAD_LIMIT', 64)):
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
        self.assertEqual(result.returncode, 2)
        popen.assert_called_once()

        class Preview:
            def poll(self):
                return None
            def terminate(self):
                pass
            def wait(self, timeout=None):
                return 0

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'big.log'
            path.write_text('stream available on node ID: 135\n' + 'y' * 100000)
            with path.open('r+') as output:
                game = Game()
                with (patch.object(live_preview.subprocess, 'Popen',
                                   side_effect=[game, Preview()]) as popen,
                      patch.object(live_preview.subprocess, 'run',
                                   return_value=_Dump(0, json.dumps([node]))),
                      patch.object(live_preview.shutil, 'which', return_value='/bin/tool'),
                      patch.object(live_preview, '_LOG_HEAD_LIMIT', 64)):
                    result = live_preview.run_gamescope(
                        ['gamescope'], {'WAYLAND_DISPLAY': 'wayland-0'}, output)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(popen.call_count, 2)


if __name__ == '__main__':
    unittest.main()
