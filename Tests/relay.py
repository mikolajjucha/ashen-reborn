"""Simulate broken datagrams and a split F9 log entry without binding any port."""
import os
import runpy
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

bridge = Path(__file__).resolve().parents[1] / 'Bridge'
sys.path.insert(0, str(bridge))
from channel import rb, fmt

packet = rb.HEAD.pack(b'RB01', 1, 200, 1, 0, 0, 0, 0) + rb.ITEM.pack(
    1, 3, b'player', 10, 20, 0, 0, 0, 0, -16, -16, 0, 16, 16, 72)
eye = b'setpos 10 20 70;setang 0 90 0\n'

with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    log = Path('ashen_r2/console.log')
    log.parent.mkdir()
    status = Path('source-state')
    with patch.dict(os.environ, RB_SESSION=tmp, RB_PLAY='1', RB_SAVE='r96guards'), \
         patch('socket.socket') as factory, patch('controls.Controls'), \
         patch('select.select') as poll, patch.object(sys, 'argv', ['record.py', tmp]):
        sock = factory.return_value
        poll.return_value = ([sock], [], [])
        def receive():
            yield packet[:10]
            yield packet[:-1]
            yield packet.replace(b'player', b'absent')
            log.write_bytes(eye)
            yield packet
            assert status.read_text() == 'playing'
            with log.open('ab') as f:
                f.write(b'Loading game from SAVE')
            yield packet
            assert status.read_text() == 'playing'
            with log.open('ab') as f:
                f.write(b'/r96guards.sav\nSpawn Server l00\n')
            yield packet
            assert status.read_text() == 'loading'
            with log.open('ab') as f:
                f.write(eye)
            yield packet
            assert status.read_text() == 'playing'
            with log.open('ab') as f:
                f.write(b'Spawn Server l01_a\nunnamed paused the game\n'+eye)
            Path('stop').touch()
            yield packet
        sock.recvfrom.side_effect = ((raw, None) for raw in receive())
        runpy.run_path(str(bridge/'record.py'))
        assert status.read_text() == 'unsupported'
        assert sock.sendto.call_count == 3
        assert all(fmt.unpack_from(call.args[0])[3:6] == (10,20,70) for call in sock.sendto.call_args_list)
print('OK • RB01, F9, L00 → L01_A')
