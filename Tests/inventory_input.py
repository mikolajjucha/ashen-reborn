"""CPU checks for IN01 key ordering, encoding, and release behavior."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Bridge'))
import controls


EXPECTED = ('w','a','s','d','space','Shift_L','Control_L','e','f',1,3,'p','F9','q','x','r',
            'Up','Down','Left','Right','Tab','1','2','3','4','5','6','7','8','9')


class FakeX:
    def __init__(self):
        self.calls = []

    def XFlush(self, display):
        self.calls.append(('flush',))


class FakeXT:
    def __init__(self):
        self.calls = []

    def XTestFakeKeyEvent(self, display, code, down, delay):
        self.calls.append(('key', code, down))

    def XTestFakeButtonEvent(self, display, code, down, delay):
        self.calls.append(('button', code, down))


class InventoryInputTests(unittest.TestCase):
    def test_order_and_in01_encoding_match_cpp(self):
        self.assertEqual(controls.buttons, EXPECTED)
        cpp = (ROOT / 'Unreal/Source/Ashen02/Ashen02.cpp').read_text()
        match = re.search(r'static const FKey Keys\[\]=\{([^}]+)\};', cpp)
        self.assertIsNotNone(match)
        cpp_keys = tuple(re.findall(r'EKeys::([A-Za-z0-9]+)', match.group(1)))
        self.assertEqual(cpp_keys, ('W','A','S','D','SpaceBar','LeftShift','LeftControl','E','F',
            'LeftMouseButton','RightMouseButton','P','F9','Q','X','R','Up','Down','Left','Right',
            'Tab','One','Two','Three','Four','Five','Six','Seven','Eight','Nine'))
        bits = (1 << 20) | (1 << 21) | (1 << 29) | (1 << 9) | (1 << 10)
        raw = controls.packet.pack(b'IN01', bits, -17, 23)
        self.assertEqual(raw, b'IN01' + bits.to_bytes(4, 'little') + (-17).to_bytes(4, 'little', signed=True) +
                         (23).to_bytes(4, 'little', signed=True))
        self.assertEqual(controls.packet.unpack(raw), (b'IN01', bits, -17, 23))

    def test_key_up_and_digits_are_keyboard_events(self):
        c = controls.Controls.__new__(controls.Controls)
        c.d = object()
        c.x = FakeX()
        c.xt = FakeXT()
        c.keys = {key: index + 100 for index, key in enumerate(EXPECTED) if isinstance(key, str)}
        c.held = 0
        pressed = (1 << 20) | (1 << 21) | (1 << 29) | (1 << 9) | (1 << 10)
        c.apply(pressed, 0, 0)
        c.apply(0, 0, 0)
        self.assertIn(('key', c.keys['1'], 1), c.xt.calls)
        self.assertIn(('key', c.keys['9'], 1), c.xt.calls)
        self.assertIn(('key', c.keys['1'], 0), c.xt.calls)
        self.assertIn(('key', c.keys['9'], 0), c.xt.calls)
        self.assertEqual([call for call in c.xt.calls if call[0] == 'button'],
                         [('button', 1, 1), ('button', 3, 1), ('button', 1, 0), ('button', 3, 0)])
        self.assertEqual(c.held, 0)


if __name__ == '__main__':
    unittest.main()
