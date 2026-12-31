"""CPU-only record.py relay checks for explicit AR04 campaign mode."""
import os
import runpy
import struct
import sys
import tempfile
import io
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Bridge'))
from channel import rb

CAMERA = b'setpos 10 20 70;setang 0 90 0\n'

def source_packet(magic, q):
    return rb.HEAD.pack(magic, q, q * 16, 1, 0, 0, 0, 0) + rb.ITEM.pack(
        1, 3, b'player', 10, 20, 0, 0, 0, 0, -16, -16, 0, 16, 16, 72)

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / 'ashen_r2').mkdir()
    log = work / 'ashen_r2/console.log'
    session = work / 'session'
    session.mkdir()
    packets = [
        source_packet(b'RB01', 1),                         # L00 campaign packet
        source_packet(b'RB01', 2),                         # delayed camera: no send
        source_packet(b'RB1A', 3),                         # wrong map while L01_A
        source_packet(b'RB1A', 4),                         # valid L01_A
        source_packet(b'RB1A', 5),                         # must never become L00
        source_packet(b'RB01', 6),                         # F9 return to L00
    ]
    sock = MagicMock()
    controls = MagicMock()
    controls.sock = MagicMock()
    def receive():
        log.write_bytes(b'Spawn Server l00\n' + CAMERA)
        yield packets[0]
        with log.open('ab') as out: out.write(b'Loading game from SAVE /r96chapter.sav\nSpawn Server L01_A: [info_landmark_L00]\n')
        yield packets[1]
        yield packets[2]
        with log.open('ab') as out: out.write(CAMERA)
        yield packets[3]
        with log.open('ab') as out: out.write(b'Loading game from SAVE /r96guards.sav\nSpawn Server l00\n' + CAMERA)
        yield packets[4]
        yield packets[5]
        (work / 'stop').touch()
        raise TimeoutError
    sock.recvfrom.side_effect = ((raw, None) for raw in receive())
    old_cwd = os.getcwd()
    os.chdir(work)
    with patch.dict(os.environ, {'RB_CAMPAIGN':'1', 'RB_PLAY':'1', 'RB_SESSION':str(session), 'RB_SAVE':'r96guards'}), \
         patch('socket.socket', return_value=sock), patch('controls.Controls', return_value=controls), \
         patch('select.select', side_effect=lambda *a: ([sock], [], [])), \
         patch.object(sys, 'argv', ['record.py', str(work)]):
        runpy.run_path(str(ROOT / 'Bridge/record.py'))
    os.chdir(old_cwd)
    sent = [call.args[0] for call in sock.sendto.call_args_list]
    tags = [(struct.unpack_from('<4sII', p)[0], struct.unpack_from('<I', p, 4)[0]) for p in sent]
    assert tags == [(b'AR04', 0), (b'AR04', 1), (b'AR04', 0)], tags
    assert all(len(p) >= 80 for p in sent)

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / 'ashen_r2').mkdir()
    (work / 'ashen_r2/console.log').write_bytes(b'Spawn Server l01_a\n' + CAMERA)
    (work / 'session').mkdir()
    sock = MagicMock()
    def receive_chapter():
        yield source_packet(b'RB1A', 1)
        (work / 'stop').touch()
        raise TimeoutError
    sock.recvfrom.side_effect = ((raw, None) for raw in receive_chapter())
    old_cwd = os.getcwd()
    os.chdir(work)
    with patch.dict(os.environ, {'RB_CAMPAIGN':'0', 'RB_SESSION':str(work / 'session')}, clear=False), \
         patch('socket.socket', return_value=sock), patch('select.select'), \
         patch.object(sys, 'argv', ['record.py', str(work)]):
        os.environ.pop('RB_PLAY', None)
        runpy.run_path(str(ROOT / 'Bridge/record.py'))
    os.chdir(old_cwd)
    assert sock.sendto.call_count == 0
    assert (work / 'map.csv').read_text().strip() == '1,L01_A'
print('OK • AR04 L00 → L01_A → F9, bad map, delayed camera, RB1A routing')

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / 'ashen_r2').mkdir()
    (work / 'ashen_r2/console.log').write_bytes(b'Spawn Server l00\n' + CAMERA)
    session = work / 'session'
    session.mkdir()
    sock = MagicMock()
    def receive_new_campaign():
        yield source_packet(b'RB01', 1)
        with (work / 'ashen_r2/console.log').open('ab') as out:
            out.write(b'input mm_player_inputs: SwordEquiped.SetValue(1)\n')
        yield source_packet(b'RB01', 2)
        with (work / 'ashen_r2/console.log').open('ab') as out:
            out.write(b'input mm_player_inputs: SwordEquiped.SetValue(0)\n')
        yield source_packet(b'RB01', 3)
        with (work / 'ashen_r2/console.log').open('ab') as out:
            out.write(b'Loading game from SAVE new\nSpawn Server l00\n' + CAMERA)
        yield source_packet(b'RB01', 4)
        (work / 'stop').touch()
        raise TimeoutError
    sock.recvfrom.side_effect = ((raw, None) for raw in receive_new_campaign())
    old_cwd = os.getcwd()
    os.chdir(work)
    output = io.StringIO()
    with patch.dict(os.environ, {'RB_CAMPAIGN':'1', 'RB_PLAY':'1', 'RB_SESSION':str(session), 'RB_SAVE':'new'}), \
         patch('socket.socket', return_value=sock), patch('controls.Controls', return_value=MagicMock()), \
         patch('select.select', side_effect=lambda *a: ([sock], [], [])), \
         patch.object(sys, 'argv', ['record.py', str(work)]), redirect_stdout(output):
        runpy.run_path(str(ROOT / 'Bridge/record.py'))
    os.chdir(old_cwd)
    sent = [call.args[0] for call in sock.sendto.call_args_list]
    assert len(sent) == 4, len(sent)
    flags = [struct.unpack_from('<I', packet, 12 + 60)[0] for packet in sent]
    assert [bool(value & (1 << 1)) for value in flags] == [True, False, True, True], (flags, output.getvalue())
    lines = output.getvalue().splitlines()
    assert lines.count('CAMPAIGN weapon-equipped') == 1, lines
    assert lines.count('CAMPAIGN weapon-sheathed') == 1, lines
    assert sum('brak potwierdzenia broni' in line for line in lines) == 1, lines
print('OK • new L00 equipment confirmations and F9 reset are relayed once')

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / 'ashen_r2').mkdir()
    log = work / 'ashen_r2/console.log'
    session = work / 'session'
    session.mkdir()
    log.write_bytes(b'Loading game from SAVE ashen_shelf\nSpawn Server l00\n' + CAMERA)
    sock = MagicMock()
    def receive_shelf():
        yield source_packet(b'RB01', 1)
        with log.open('ab') as out:
            out.write(b'input mm_player_inputs: SwordEquiped.SetValue(1)\n')
        yield source_packet(b'RB01', 2)
        (work / 'stop').touch()
        raise TimeoutError
    sock.recvfrom.side_effect = ((raw, None) for raw in receive_shelf())
    old_cwd = os.getcwd()
    os.chdir(work)
    output = io.StringIO()
    with patch.dict(os.environ, {
        'RB_CAMPAIGN':'1', 'RB_PLAY':'1', 'RB_SESSION':str(session),
        'RB_SAVE':'ashen_shelf', 'RB_VERIFY':'1', 'RB_TEST_FROM_SHELF':'1',
    }), patch('socket.socket', return_value=sock), \
         patch('controls.Controls', return_value=MagicMock()), \
         patch('select.select', side_effect=lambda *a: ([sock], [], [])), \
         patch.object(sys, 'argv', ['record.py', str(work)]), redirect_stdout(output):
        runpy.run_path(str(ROOT / 'Bridge/record.py'))
    os.chdir(old_cwd)
    sent = [call.args[0] for call in sock.sendto.call_args_list]
    assert len(sent) == 2, len(sent)
    flags = [struct.unpack_from('<I', packet, 12 + 60)[0] for packet in sent]
    assert flags[0] & (1 << 1), flags
    assert not flags[0] & (1 << 16), flags
    assert flags[0] & (1 << 5), flags
    assert not flags[1] & (1 << 1), flags
    assert 'CAMPAIGN weapon-equipped' in output.getvalue(), output.getvalue()
print('OK • verified ashen_shelf restores L00 objectives and waits for SwordEquiped')
