"""Measured ragdoll fitting for the calibrated arena guard fall.

While a kicked ``npc_necro_guard`` has a stably identified ``prop_ragdoll``
body, the rendered guard follows that body's measured AABB instead of the
guard's own stale origin.  Any uncertainty keeps the previous behaviour.

A link is keyed by entity id + serial on both sides and forms only at the
moment a body newly appears: the body must be in direct contact with the
hull of a guard that was already present in the previous sample.  A body
that was already lying there in the previous sample can never be adopted,
so a standing guard is never bound to another NPC's old corpse, and if
several guards are similarly close to the same new body, or several new
bodies are similarly close to one guard, no link forms at all.  A live
link breaks when either side is missing or changes serial, when the
guard or the body centre leaves the calibrated region, or when the two
origins diverge beyond the valid flight separation.

The ragdoll origin is not its feet, so the anchor is derived from the
body AABB: horizontally the AABB centre, vertically the AABB bottom for
contact/hit poses and the AABB centre (offset by half the guard's own
measured hull height, i.e. the pose mesh's standing extent) for a
falling pose.  The pose kind follows the measured hull shape: a tall
body falls, a flat body lies, and a body whose bottom has reached the
calibrated pit floor rests on the ground.
"""
import math
from collections import namedtuple

# Calibrated arena fall region, shared with channel.guard_pose.
REGION_X = (1330.0, 1490.0)
REGION_Y = (320.0, 800.0)
REGION_Z = (-580.0, -300.0)
GROUND_Z = -502.0
HIT_Y = 404.0
FALL_Y = 429.0

# Direct AABB contact at the body's first sample, allowing for hull
# quantisation, and the link break distance: valid flight peaks near
# 62 units of origin separation, so clearly more than that is a break.
CONTACT_GAP = 1.0
LINK_MAX_DIVERGENCE = 72.0

Motion = namedtuple('Motion', ('position', 'kind', 'center_y'))


def in_fall_region(pt):
    x, y, z = pt
    return (REGION_X[0] <= x <= REGION_X[1]
            and REGION_Y[0] <= y <= REGION_Y[1]
            and REGION_Z[0] <= z <= REGION_Z[1])


def _aabb(entity):
    pos, lo, hi = entity[2], entity[4], entity[5]
    low = tuple(pos[i] + min(lo[i], hi[i]) for i in range(3))
    high = tuple(pos[i] + max(lo[i], hi[i]) for i in range(3))
    return low, high


def _gap(a, b):
    total = 0.0
    for i in range(3):
        delta = max(a[0][i] - b[1][i], b[0][i] - a[1][i], 0.0)
        total += delta * delta
    return math.sqrt(total)


def _center(box):
    return tuple((box[0][i] + box[1][i]) * 0.5 for i in range(3))


def _motion(guard, ragdoll):
    g_low, g_high = _aabb(guard)
    r_low, r_high = _aabb(ragdoll)
    center = tuple((r_low[i] + r_high[i]) * 0.5 for i in range(3))
    dims = tuple(r_high[i] - r_low[i] for i in range(3))
    body_height = g_high[2] - g_low[2]
    if r_low[2] < GROUND_Z:
        kind = 'ground'
    elif center[1] < HIT_Y:
        kind = 'hit'
    elif dims[2] >= max(dims[0], dims[1]):
        kind = 'fall'
    elif center[1] > FALL_Y:
        # A measured body flatter than it is tall lies, even mid-flight.
        kind = 'ground'
    else:
        kind = 'fall'
    if kind == 'fall' and body_height > 0.0:
        anchor_z = center[2] - body_height * 0.5
    else:
        anchor_z = r_low[2]
    return Motion((center[0], center[1], anchor_z), kind, center[1])


class GuardMotionTracker:
    """Stateful guard -> ragdoll associations for one packet stream.

    ``update`` must be called once per sample, including samples with no
    guard at all, so missing entities expire their links and a body that
    is already present can never become "new" later.
    """

    def __init__(self):
        self._links = {}
        self._prev_guards = {}
        self._prev_bodies = set()

    def _breaks(self, guard, body):
        if guard is None or body is None:
            return True
        if not in_fall_region(guard[2]) or not in_fall_region(_center(_aabb(body))):
            return True
        return math.dist(guard[2], body[2]) > LINK_MAX_DIVERGENCE

    def update(self, guards, ragdolls):
        """Return {guard_id: Motion} for guards with a live association."""
        guards = guards or {}
        ragdolls = ragdolls or {}

        # Break links on a missing or re-serialled side, a region exit,
        # or an origin separation beyond the valid flight maximum.
        self._links = {
            key: body_key
            for key, body_key in self._links.items()
            if key[0] in guards and guards[key[0]][0] == key[1]
            and body_key[0] in ragdolls and ragdolls[body_key[0]][0] == body_key[1]
            and not self._breaks(guards[key[0]], ragdolls[body_key[0]])
        }
        linked_bodies = set(self._links.values())

        # Form links only for bodies that appear in this sample, against
        # the hull the guard had in the previous sample.
        new_bodies = {
            body_id: body for body_id, body in ragdolls.items()
            if (body_id, body[0]) not in self._prev_bodies
            and (body_id, body[0]) not in linked_bodies
        }
        pairs = []
        heights = {}
        if new_bodies:
            for guard_id, guard in guards.items():
                key = (guard_id, guard[0])
                if key in self._links:
                    continue
                prev = self._prev_guards.get(guard_id)
                if prev is None or prev[0] != guard[0] or not in_fall_region(prev[2]):
                    continue
                g_box = _aabb(prev)
                heights[guard_id] = g_box[1][2] - g_box[0][2]
                g_center = _center(g_box)
                for body_id, body in new_bodies.items():
                    r_box = _aabb(body)
                    if _gap(g_box, r_box) > CONTACT_GAP:
                        continue
                    pairs.append((math.dist(g_center, _center(r_box)),
                                  guard_id, guard[0], body_id, body[0]))

        # Refuse ambiguous pairings: several similarly close guards for
        # one body, or several similarly close bodies for one guard.
        def margin(guard_id):
            return max(1.0, 0.1 * heights.get(guard_id, 0.0))

        refused_guards, refused_bodies = set(), set()
        by_guard, by_body = {}, {}
        for pair in pairs:
            by_guard.setdefault(pair[1], []).append(pair)
            by_body.setdefault(pair[3], []).append(pair)
        for guard_id, group in by_guard.items():
            group.sort()
            if len(group) > 1 and group[1][0] - group[0][0] <= margin(guard_id):
                refused_guards.add(guard_id)
        for body_id, group in by_body.items():
            group.sort()
            if len(group) > 1 and group[1][0] - group[0][0] <= margin(group[0][1]):
                refused_bodies.add(body_id)

        pairs.sort()
        claimed = set()
        for _, guard_id, guard_serial, body_id, body_serial in pairs:
            if guard_id in refused_guards or body_id in refused_bodies:
                continue
            if (guard_id, guard_serial) in self._links or body_id in claimed:
                continue
            if (body_id, body_serial) in linked_bodies:
                continue
            self._links[(guard_id, guard_serial)] = (body_id, body_serial)
            linked_bodies.add((body_id, body_serial))
            claimed.add(body_id)

        motions = {
            guard_id: _motion(guards[guard_id], ragdolls[body_id])
            for (guard_id, _), (body_id, _) in self._links.items()
            if guard_id in guards and body_id in ragdolls
        }
        self._prev_guards = {
            guard_id: (guard[0], guard[1], tuple(guard[2]), guard[3],
                       tuple(guard[4]), tuple(guard[5]))
            for guard_id, guard in guards.items()
        }
        self._prev_bodies = {(body_id, body[0]) for body_id, body in ragdolls.items()}
        return motions
