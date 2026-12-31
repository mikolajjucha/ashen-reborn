"""Exercise the map filter using synthetic save headers only."""
import os
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Bridge'))
from saves import map_name


def sample(name=b'L00', version=115):
    block = bytearray(52)
    struct.pack_into('<H', block, 16, 32)
    block[20:20+len(name)] = name
    return struct.pack('<4s4I', b'JSAV', version, 52, 1, 4) + b'map\0' + block


def reject(slot='r96guards'):
    try:
        map_name(slot)
    except ValueError:
        return
    raise AssertionError(slot)


with tempfile.TemporaryDirectory() as td:
    host = Path(td)
    os.environ['RB_HOST'] = str(host)
    save = host / 'game/mm/SAVE/r96guards.sav'
    save.parent.mkdir(parents=True)
    save.write_bytes(sample())
    reject()
    (host / '.ashen-l00-sandbox').touch()
    assert map_name('r96guards') == 'L00'
    save.write_bytes(sample(b'l01_a'))
    assert map_name('r96guards') == 'L01_A'
    reject('../r96guards')
    for data in (sample(version=114), sample()[:19], sample()[:-1], bytes(76)):
        save.write_bytes(data)
        reject()
    target = host / 'outside.sav'
    target.write_bytes(sample())
    save.unlink()
    save.symlink_to(target)
    reject()
print('OK • filtr zapisów JSAV')

with tempfile.TemporaryDirectory() as td:
    host = Path(td).resolve()
    os.environ['RB_HOST'] = str(host)
    save = host / 'game/mm/SAVE/autosave.sav'
    save.parent.mkdir(parents=True)
    save.write_bytes(sample(b'L01_A'))

    def reject_autosave():
        try:
            map_name('autosave', campaign=True)
        except (ValueError, OSError):
            return
        raise AssertionError('Nieprawidłowy autosave')

    reject_autosave()
    marker = host / '.ashen-l00-sandbox'
    marker.touch()
    reject('autosave')
    assert map_name('autosave', campaign=True) == 'L01_A'
    for data in (sample(), sample(b'L01_B'), sample(b'L01_A', 114),
                 sample(b'L01_A')[:-1], bytes(76)):
        save.write_bytes(data)
        reject_autosave()
    target = host / 'outside.sav'
    target.write_bytes(sample(b'L01_A'))
    save.unlink()
    save.symlink_to(target)
    reject_autosave()
    save.unlink()
    save.write_bytes(target.read_bytes())
    marker.unlink()
    marker.symlink_to(target)
    reject_autosave()
print('OK • autosave kampanii L01_A')

with tempfile.TemporaryDirectory() as td:
    host = Path(td).resolve()
    os.environ['RB_HOST'] = str(host)
    os.environ.pop('RB_VERIFY', None)
    os.environ.pop('RB_TEST_SHELF_SAVE', None)
    os.environ.pop('RB_TEST_FROM_SHELF', None)
    os.environ.pop('RB_TEST_TUNNEL', None)
    save = host / 'game/mm/SAVE/ashen_shelf.sav'
    save.parent.mkdir(parents=True)
    save.write_bytes(sample())
    (host / '.ashen-l00-sandbox').touch()
    try:
        map_name('ashen_shelf', campaign=True)
    except ValueError:
        pass
    else:
        raise AssertionError('ashen_shelf must be diagnostics-only')
    os.environ.update(RB_VERIFY='1', RB_TEST_SHELF_SAVE='1')
    assert map_name('ashen_shelf', campaign=True) == 'L00'
    save.write_bytes(sample(b'L01_A'))
    try:
        map_name('ashen_shelf', campaign=True)
    except ValueError:
        pass
    else:
        raise AssertionError('ashen_shelf must be L00 only')
print('OK • ashen_shelf tylko diagnostycznie i tylko L00')

with tempfile.TemporaryDirectory() as td:
    host = Path(td).resolve()
    os.environ['RB_HOST'] = str(host)
    for key in ('RB_VERIFY', 'RB_TEST_SHELF_SAVE', 'RB_TEST_FROM_SHELF', 'RB_TEST_TUNNEL',
                'RB_TEST_FROM_ARCH', 'RB_TEST_SWORD'):
        os.environ.pop(key, None)
    save = host / 'game/mm/SAVE/autosave.sav'
    save.parent.mkdir(parents=True)
    save.write_bytes(sample(b'L00'))
    marker = host / '.ashen-l00-sandbox'
    marker.touch()

    def reject_arch():
        try:
            map_name('autosave', campaign=True)
        except (ValueError, OSError):
            return
        raise AssertionError('autosave L00 must require verified arch+sword flags')

    reject_arch()
    os.environ.update(RB_TEST_FROM_ARCH='1', RB_TEST_SWORD='1')
    reject_arch()
    os.environ.update(RB_VERIFY='1')
    os.environ.pop('RB_TEST_SWORD', None)
    reject_arch()
    os.environ.update(RB_VERIFY='1', RB_TEST_FROM_ARCH='1', RB_TEST_SWORD='1')
    assert map_name('autosave', campaign=True) == 'L00'
    save.write_bytes(sample(b'L01_A'))
    reject_arch()
    target = host / 'outside.sav'
    target.write_bytes(sample(b'L00'))
    save.unlink()
    save.symlink_to(target)
    reject_arch()
    save.unlink()
    save.write_bytes(target.read_bytes())
    marker.unlink()
    marker.symlink_to(target)
    reject_arch()
print('OK • autosave L00 tylko diagnostycznie przy RB_VERIFY=1, RB_TEST_FROM_ARCH=1, RB_TEST_SWORD=1')

with tempfile.TemporaryDirectory() as td:
    host = Path(td).resolve()
    os.environ['RB_HOST'] = str(host)
    for key in ('RB_VERIFY', 'RB_TEST_SHELF_SAVE', 'RB_TEST_FROM_SHELF', 'RB_TEST_TUNNEL',
                'RB_TEST_FROM_ARCH', 'RB_TEST_SWORD', 'RB_TEST_FROM_UNDEAD', 'RB_TEST_UNDEAD'):
        os.environ.pop(key, None)
    save = host / 'game/mm/SAVE/autosave.sav'
    save.parent.mkdir(parents=True)
    save.write_bytes(sample(b'L00'))
    marker = host / '.ashen-l00-sandbox'
    marker.touch()

    def reject_undead():
        try:
            map_name('autosave', campaign=True)
        except (ValueError, OSError):
            return
        raise AssertionError('autosave L00 must require verified undead flags and exclusivity')

    reject_undead()
    os.environ.update(RB_TEST_FROM_UNDEAD='1', RB_TEST_UNDEAD='1')
    reject_undead()
    os.environ.update(RB_VERIFY='1')
    os.environ.pop('RB_TEST_UNDEAD', None)
    reject_undead()
    os.environ.update(RB_VERIFY='1', RB_TEST_FROM_UNDEAD='1', RB_TEST_UNDEAD='1', RB_TEST_FROM_ARCH='1', RB_TEST_SWORD='1')
    reject_undead()
    os.environ.pop('RB_TEST_FROM_ARCH', None)
    os.environ.pop('RB_TEST_SWORD', None)
    os.environ.update(RB_TEST_FROM_SHELF='1')
    reject_undead()
    os.environ.pop('RB_TEST_FROM_SHELF', None)
    os.environ.update(RB_TEST_SHELF_SAVE='1')
    reject_undead()
    os.environ.pop('RB_TEST_SHELF_SAVE', None)
    assert map_name('autosave', campaign=True) == 'L00'
    save.write_bytes(sample(b'L01_A'))
    reject_undead()
    target = host / 'outside.sav'
    target.write_bytes(sample(b'L00'))
    save.unlink()
    save.symlink_to(target)
    reject_undead()
    save.unlink()
    save.write_bytes(target.read_bytes())
    marker.unlink()
    marker.symlink_to(target)
    reject_undead()
print('OK • autosave L00 tylko diagnostycznie przy RB_VERIFY=1, RB_TEST_FROM_UNDEAD=1, RB_TEST_UNDEAD=1')
