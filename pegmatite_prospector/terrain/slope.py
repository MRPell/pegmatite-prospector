"""Slope from a DEM."""

import numpy as np


def slope_degrees(dem, cellsize):
    """Return slope in degrees from horizontal.

    `np.gradient` yields the derivative along rows first, then columns; both
    are metres of rise per metre of run once `cellsize` is supplied.
    """
    dz_drow, dz_dcol = np.gradient(dem, cellsize)
    return np.degrees(np.arctan(np.hypot(dz_dcol, dz_drow)))
