"""Finish an E press that reaches a lock but misses the thin ray a key needs.

TG01 (use_target.h) names the socket that takes an item from the inventory.
The game inserts the key only while E is down and a thin ray from the eye meets
the 14 unit socket; +use alone also accepts a miss of 7 units and then does
nothing. After one E press this holds E and turns the view to the socket with
ordinary mouse motion, for at most half a second and 30 degrees. Moving the mouse firmly
ends it. RB_USE_ASSIST=0 switches it off.
"""
import math, os, re, struct
from pathlib import Path

target = struct.Struct('<4sIIIiiiIif3f3f3f3fiI3f3f24s32s')
E = 1 << 7
DEAD, AWAY, EYE, SOCKET, RAY, HULL = 2, 4, 8, 32, 64, 128
FRESH, LIMIT, SETTLE, TURN, ABORT = .15, .5, .15, 30., 60


def degrees_per_count():
    # record.py runs in the directory of the private game copy.
    try:
        found = re.search(r'(?m)^\s*"?sensitivity"?\s+"([\d.]+)"', Path('mm/cfg/config.cfg').read_text('latin1'))
        return min(max(float(found[1]), .5), 20.) * .022
    except (OSError, TypeError, ValueError):
        return 3 * .022


def text(raw):
    return raw.split(b'\0')[0].decode('latin1')


class Assist:
    def __init__(self, say=lambda *words: None, scale=None):
        self.on = os.environ.get('RB_USE_ASSIST') != '0'
        self.say = say
        self.scale = scale or degrees_per_count()
        self.at, self.seq, self.now = -10., 0, None
        self.until = 0.
        self.wait = self.turned = self.mouse = 0.
        self.pressed = False
        self.sent = self.before = None

    def receive(self, raw, now):
        data = target.unpack(raw)
        if data[0] != b'TG01':
            return
        last = self.now['angles'] if self.now else None
        keys = 'flags action id serial model highlighted stealth'.split()
        self.now = dict(zip(keys, data[3:10]), eye=data[10:13], angles=((data[13] + 180) % 360 - 180, *data[14:16]), socket=data[22],
                        lo=data[24:27], hi=data[27:30], type=text(data[30]), name=text(data[31]))
        self.at, self.seq = now, data[1]
        # The motion has arrived when the view moved and then stood still. What it
        # really turned corrects the counts per degree for the next step.
        if self.sent and self.now['angles'] == last and last != self.before:
            turned = math.hypot(self.now['angles'][0] - self.before[0],
                                (self.now['angles'][1] - self.before[1] + 180) % 360 - 180)
            if turned > .5:
                self.scale = min(max(turned / self.sent, .01), .5)
            self.sent, self.wait = None, now

    def stop(self, why=None):
        if self.until and why:
            self.say('assist', why, 'turned %.1f' % self.turned)
        self.until = 0.

    def step(self, bits, dx, dy, now, blocked=False):
        """Once per IN01: the bits to hold and mouse counts to add."""
        down = bool(bits & E)
        rising, self.pressed = down and not self.pressed, down
        t = self.now if now - self.at < FRESH else None
        if rising:
            # One line per press: this is what "E does nothing" is traced from.
            self.say('E', 'no target data' if not t else 'action %d %s #%d %s socket %d ray %d' % (
                t['action'], t['type'] or '-', t['id'], t['name'] or '-', t['socket'], bool(t['flags'] & RAY)))
            if self.on and not blocked and t and t['flags'] & SOCKET and t['flags'] & HULL and t['flags'] & EYE and not t['flags'] & (DEAD | AWAY):
                self.until, self.wait, self.turned, self.mouse = now + LIMIT, now, 0., 0.
                self.socket, self.sent = t['socket'], None
        if not self.until:
            return bits, 0, 0
        self.mouse += abs(dx) + abs(dy)
        if blocked or not t or t['flags'] & (DEAD | AWAY):
            self.stop('stopped')
        elif t['socket'] != self.socket:
            # Used up, or out of reach: either way there is nothing left to aim at.
            self.stop('done')
        elif self.mouse > ABORT:
            self.stop('mouse moved')
        elif now > self.until:
            self.stop('timeout')
        if not self.until:
            return bits, 0, 0
        if t['flags'] & RAY or now < self.wait:
            return bits | E, 0, 0
        way = [(a + b) / 2 - e for a, b, e in zip(t['lo'], t['hi'], t['eye'])]
        yaw = math.degrees(math.atan2(way[1], way[0])) - t['angles'][1]
        yaw = (yaw + 180) % 360 - 180
        pitch = math.degrees(-math.atan2(way[2], math.hypot(way[0], way[1]))) - t['angles'][0]
        size = math.hypot(yaw, pitch)
        if self.turned + size * .6 > TURN:
            self.stop('too far')
            return bits, 0, 0
        self.turned += size * .6
        self.wait = now + SETTLE
        x, y = round(-yaw * .6 / self.scale), round(pitch * .6 / self.scale)
        self.sent, self.before = math.hypot(x, y) or None, t['angles']
        return bits | E, x, y
