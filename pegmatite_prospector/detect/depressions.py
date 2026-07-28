"""Closed-depression extraction by fill-difference."""

import numpy as np
from skimage.morphology import reconstruction


def fill_depressions(dem):
    """Return `dem` with every closed depression filled to its spill point.

    Grayscale morphological reconstruction by erosion: the seed is held high
    everywhere except the border, and eroding it down against the DEM leaves
    each hollow filled to the lowest point on its rim.

    Raises
    ------
    TypeError
        If `dem` is not a floating-point array. Integer DEMs silently truncate
        sub-metre depths to zero; the caller must convert upstream.
    """
    if not np.issubdtype(dem.dtype, np.floating):
        raise TypeError(
            f"elevation must be floating-point metres; received dtype {dem.dtype!r}"
        )
    seed = np.full_like(dem, dem.max())
    seed[0, :] = dem[0, :]
    seed[-1, :] = dem[-1, :]
    seed[:, 0] = dem[:, 0]
    seed[:, -1] = dem[:, -1]
    return reconstruction(seed, dem, method="erosion")


def depression_depth(dem):
    """Metres of fill required at each cell. Zero outside closed depressions.

    Note the consequence on sloping ground: a pit whose downhill rim is lower
    than its uphill rim retains only the depth below its spill point, so
    measured depth understates excavated depth as gradient rises. That is a
    property of the method, not a bug, and it is why `morphometry` thresholds
    on retained depth rather than assuming true depth.
    """
    return fill_depressions(dem) - dem
