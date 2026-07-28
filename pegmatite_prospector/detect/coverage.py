"""Ground-return density and the confidence of a negative result.

Under dense canopy some cells receive few or no ground returns, and the
detector reports no candidates there. In the output that is indistinguishable
from "no candidates exist there" unless coverage is published alongside. The
map of where we cannot see is nearly as valuable as the candidate list: it is
where a lost working could still be hiding despite the model finding nothing.
"""

import numpy as np


def coverage_confidence(ground_return_counts, cellsize, target_density=4.0):
    """Return 0-1 confidence that a cell was actually observed.

    `ground_return_counts` is ground-classified returns per cell.
    `target_density` is returns per square metre at which detection is
    considered fully reliable; QL1 specifies 8 pulses/m2 aggregate nominal
    pulse density, of which only a fraction reaches the ground under conifer
    canopy, so the default is deliberately below spec.
    """
    density = np.asarray(ground_return_counts, dtype=float) / (cellsize**2)
    return np.clip(density / target_density, 0.0, 1.0)


def blind_spot_mask(confidence, threshold=0.25):
    """True where a negative detection result carries no weight."""
    return np.asarray(confidence) < threshold
