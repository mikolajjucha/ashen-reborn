"""Source displacement triangulation in the grid rotated to startPosition."""
from functools import lru_cache

import numpy as np


@lru_cache(maxsize=8)
def triangles(size):
    """Corner 0 at top left, columns toward face corner 3, rows toward 1.

    The odd stride makes flat-index parity equal to (row+column)%2.
    Within each pair, match the order of the BSP lump 48 triangle flags.
    The winding is the same as the original mesh.world before its plane check.
    """
    if size < 3 or (size - 1) & (size - 2):
        raise ValueError(f"Invalid displacement side: {size}")
    i = np.arange(size * size).reshape(size, size)[:-1, :-1].ravel()
    offsets = np.where((i[:, None] & 1) == 0,
                       [0, size + 1, size, 0, 1, size + 1],
                       [0, 1, size, 1, size + 1, size])
    out = (i[:, None] + offsets).reshape(-1, 3)
    out.flags.writeable = False
    return out
