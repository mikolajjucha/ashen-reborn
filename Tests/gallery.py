"""Verify matching sample IDs, PNG dimensions and replay completion."""
import struct
import sys
from pathlib import Path

folder, packets = map(Path, sys.argv[1:3])
size = tuple(map(int, sys.argv[3:5]))
frames = [p[2] for p in struct.iter_unpack('<4sQI9f3i', packets.read_bytes())]
if not frames or len(set(frames)) != len(frames):
    sys.exit('Pusta lista lub powtórzone numery próbek')
for q in frames:
    path = folder / f'{q}.png'
    with path.open('rb') as f:
        header = f.read(24)
        f.seek(-12, 2)
        end = f.read(12)
    if (header[:8] != b'\x89PNG\r\n\x1a\n' or header[12:16] != b'IHDR'
            or struct.unpack('>II', header[16:]) != size or end[4:8] != b'IEND'):
        sys.exit(f'Błędny PNG lub rozdzielczość: {path}')
if f'GALLERY received=0 applied={len(frames)} ' not in (folder / 'report').read_text():
    sys.exit('Niepełna galeria UE5')
print(f'OK • {len(frames)} ujęć • {size[0]} × {size[1]}')
