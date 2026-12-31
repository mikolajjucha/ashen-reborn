"""Camera-space placement for first-person (view-model) geometry.

One shared transform for every hero exporter.  Input points are skinned
in the model space of ``first_basic.mdl``; the result is in the camera
frame -- X forward, Y left, Z up -- still in Source units, ready for
``mesh.gl`` exactly like the old eye-relative points were.

Modes (see Docs/ANIMACJA.md):

- ``bone``: the camera is bone 3 (``SK_Camera_Eyes``) with its rotation.
  The bone axes are X forward, Y down, Z left, so the output is the
  point expressed on those axes with the down axis flipped to up.
- ``delta``: the model origin is the camera at rest, and the camera then
  follows the full motion (position and rotation) of the camera bone
  relative to its rest pose (``first_animations_basic``, sequence 18,
  frame 0).  With the game's default viewmodel_fov of 85 and its native
  4:3 frame, none of the 34 measured clips shows a cut sleeve edge.

For a separate weapon FOV, Y and Z are scaled by
``tan(85/2) / tan(fov/2)`` so the geometry keeps the framing it had at
the reference FOV of 85 degrees.
"""
from __future__ import annotations

import math

import numpy as np

MODE = "delta"
FOV = 85.0
REFERENCE_FOV = 85.0
CAMERA_BONE = 3
_REST_ANIM = "mm/models/npc/player/first_animations_basic.mdl"
_REST_SEQUENCE = 18

_rest_camera = None


def _rest_camera_matrix():
    global _rest_camera
    if _rest_camera is None:
        import rig

        anim = rig.get(_REST_ANIM)
        _rest_camera = rig.pose(anim, _REST_SEQUENCE, 0)[CAMERA_BONE].copy()
    return _rest_camera


def camera_space(q, points, mode=MODE, fov=FOV):
    """Express skinned model-space ``points`` in the camera frame.

    ``q`` is the bone pose (``rig.pose`` result) the points were skinned
    with.  Accepts one point ``(3,)`` or many ``(N, 3)`` and returns the
    same shape, in Source units: X forward, Y left, Z up.
    """
    q = np.asarray(q, dtype=float)
    pts = np.asarray(points, dtype=float)
    if q.ndim != 3 or q.shape[1:] != (4, 4) or q.shape[0] <= CAMERA_BONE:
        raise ValueError("Niepoprawna poza kości dla układu kamery")
    if pts.shape[-1:] != (3,):
        raise ValueError("Punkty muszą mieć ostatnią współrzędną o rozmiarze 3")
    fov = float(fov)
    if not 0.0 < fov < 180.0:
        raise ValueError("FOV musi leżeć w przedziale (0, 180)")

    camera = q[CAMERA_BONE]
    if mode == "bone":
        # Coordinates on the bone axes (forward, down, left), then flip
        # down to up: (forward, left, up).
        along = (pts - camera[:3, 3]) @ camera[:3, :3]
        out = along[..., [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    elif mode == "delta":
        move = _rest_camera_matrix() @ np.linalg.inv(camera)
        out = pts @ move[:3, :3].T + move[:3, 3]
    else:
        raise ValueError(f"Nieznany tryb układu kamery: {mode!r}")

    scale = math.tan(math.radians(REFERENCE_FOV / 2.0)) / math.tan(math.radians(fov / 2.0))
    out = np.array(out, dtype=float, copy=True)
    out[..., 1] *= scale
    out[..., 2] *= scale
    return out
