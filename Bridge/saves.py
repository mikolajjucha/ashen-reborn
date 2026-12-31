"""Read the JSAV v115 header in the marked local game copy."""
import os
import struct
import sys
from pathlib import Path

saves = ('r96guards', 'r96upper', 'r96end', 'r96film', 'r96chapter')

def check_new_campaign():
    host = Path(os.environ['RB_HOST']).resolve()
    bsp = host / 'game/ashen_r2/maps/l00.bsp'
    if not (host / '.ashen-l00-sandbox').is_file() or bsp.resolve() != bsp:
        raise ValueError('Wymagana lokalna kopia RB_HOST')
    with bsp.open('rb') as f:
        if f.read(4) != b'VBSP':
            raise ValueError('Nieprawidłowy nagłówek BSP L00')

def shelf_probe_enabled():
    return (os.getenv('RB_VERIFY') == '1' and (
            (os.getenv('RB_TEST_FROM_SHELF') == '1' and os.getenv('RB_TEST_TUNNEL') == '1')
            or os.getenv('RB_TEST_SHELF_SAVE') == '1'))


def arch_probe_enabled():
    return (os.getenv('RB_VERIFY') == '1'
            and os.getenv('RB_TEST_FROM_ARCH') == '1'
            and os.getenv('RB_TEST_SWORD') == '1'
            and os.getenv('RB_TEST_FROM_UNDEAD') != '1')


def undead_probe_enabled():
    return (os.getenv('RB_VERIFY') == '1'
            and os.getenv('RB_TEST_FROM_UNDEAD') == '1'
            and os.getenv('RB_TEST_UNDEAD') == '1'
            and os.getenv('RB_TEST_FROM_ARCH') != '1'
            and os.getenv('RB_TEST_FROM_SHELF') != '1'
            and os.getenv('RB_TEST_SHELF_SAVE') != '1')


def map_name(name, chapter_probe=False, *, campaign=False):
    if os.getenv('RB_TEST_FROM_ARCH') == '1' and os.getenv('RB_TEST_FROM_UNDEAD') == '1':
        raise ValueError('Nie można łączyć RB_TEST_FROM_ARCH=1 i RB_TEST_FROM_UNDEAD=1')
    shelf_probe = campaign and name == 'ashen_shelf' and shelf_probe_enabled()
    arch_probe = campaign and name == 'autosave' and arch_probe_enabled()
    undead_probe = campaign and name == 'autosave' and undead_probe_enabled()
    if name not in saves and not (campaign and name == 'autosave') and not shelf_probe:
        raise ValueError('Nieznany zapis')
    if chapter_probe and name != 'r96chapter':
        raise ValueError('Tryb diagnostyczny L01 wymaga zapisu r96chapter')
    host = Path(os.environ['RB_HOST']).resolve()
    marker = host / '.ashen-l00-sandbox'
    if name == 'autosave' and (Path(os.environ['RB_HOST']).absolute() != host or marker.is_symlink()):
        raise ValueError('Niedozwolony link symboliczny RB_HOST')
    path = host / 'game/mm/SAVE' / (name + '.sav')
    if not (host / '.ashen-l00-sandbox').is_file() or path.resolve() != path or not path.is_file():
        raise ValueError('Wymagana lokalna kopia RB_HOST')
    with path.open('rb') as f:
        header = f.read(20)
        if len(header) != 20:
            raise ValueError('Niepełny nagłówek zapisu')
        magic, version, length, _, tokens = struct.unpack('<4s4I', header)
        if magic != b'JSAV' or version != 115 or not 52 <= length <= 65536 or tokens > 1<<20:
            raise ValueError('Nieobsługiwany format zapisu')
        if os.fstat(f.fileno()).st_size < 20 + tokens + length:
            raise ValueError('Ucięty blok zapisu')
        f.seek(20 + tokens)
        block = f.read(52)
    if len(block) != 52 or struct.unpack_from('<H',block,16)[0] != 32:
        raise ValueError('Nieznany układ nagłówka mapy')
    level = block[20:52].partition(b'\0')[0].decode('ascii').upper()
    if shelf_probe and level != 'L00':
        raise ValueError('ashen_shelf jest dozwolony diagnostycznie wyłącznie dla L00')
    if arch_probe and level != 'L00':
        raise ValueError('autosave z RB_TEST_FROM_ARCH=1 jest dozwolony diagnostycznie wyłącznie dla L00')
    if undead_probe and level != 'L00':
        raise ValueError('autosave z RB_TEST_FROM_UNDEAD=1 jest dozwolony diagnostycznie wyłącznie dla L00')
    if name == 'autosave' and not arch_probe and not undead_probe and level != 'L01_A':
        raise ValueError('Automatyczny zapis musi prowadzić do L01_A')
    return level

if __name__ == '__main__':
    args = sys.argv[1:]
    chapter_probe = args[:1] == ['--chapter-probe']
    campaign = args[:1] == ['--campaign']
    if chapter_probe or campaign:
        args = args[1:]
    if campaign and args == ['new']:
        try:
            check_new_campaign()
        except (OSError, ValueError) as err:
            sys.exit(str(err))
        print('new L00 kampania')
        sys.exit(0)
    if chapter_probe:
        if args != ['r96chapter']:
            sys.exit('Użycie: saves.py --chapter-probe r96chapter')
    selected = args or saves
    for name in selected:
        try:
            level = map_name(name, chapter_probe=chapter_probe, campaign=campaign)
        except (OSError,ValueError) as err:
            if sys.argv[1:]:
                sys.exit(str(err))
            print(name, 'niedostępny')
            continue
        if chapter_probe:
            if level != 'L01_A':
                sys.exit(f'{name} prowadzi do {level}, oczekiwano L01_A.')
            print(name, level, 'diagnostyka izolowana')
        elif campaign:
            if name == 'autosave' and (arch_probe_enabled() or undead_probe_enabled()):
                if level != 'L00':
                    sys.exit(f'{name} prowadzi do {level}, oczekiwano L00.')
                print(name, level, 'diagnostyka izolowana')
            else:
                expected = 'L01_A' if name in ('r96chapter', 'autosave') else 'L00'
                if level != expected:
                    sys.exit(f'{name} prowadzi do {level}, oczekiwano {expected}.')
                print(name, level, 'kampania')
        elif level != 'L00':
            if sys.argv[1:]:
                sys.exit(f'{name} prowadzi do {level}. Renderer obsługuje L00.')
            print(name, level, 'poza zakresem L00')
        else:
            print(name, level)
