"""Curvature from a DEM."""

import numpy as np


def laplacian_curvature(dem, cellsize):
    """Return the Laplacian of elevation, in inverse metres.

    Positive is concave-up (a hollow collects here), negative is convex (a
    mound sheds). Total curvature only: profile/plan decomposition is not
    split out because nothing downstream distinguishes them yet.
    """
    dz_drow, dz_dcol = np.gradient(dem, cellsize)
    d2z_drow2 = np.gradient(dz_drow, cellsize, axis=0)
    d2z_dcol2 = np.gradient(dz_dcol, cellsize, axis=1)
    return d2z_drow2 + d2z_dcol2
