"""Local relief: elevation with the regional trend removed."""

import numpy as np
from scipy.ndimage import gaussian_filter


def local_relief(dem, cellsize, smoothing_radius=5.0):
    """Return `dem` minus a smoothed version of itself, in metres.

    A high-pass filter. Positive values are mounds, negative are hollows, and
    hillslope gradient cancels out, which is what lets a 0.4 m pit stay visible
    on ground that drops 30 m across the tile.

    `smoothing_radius` is in metres and must exceed the features being hunted;
    anything smaller filters away the signal along with the trend. At 0.5 m
    cells the default passes metre-scale pits and rejects hillslope form.

    This is trend removal by Gaussian high-pass, not Hesse's full LRM (which
    interpolates a purged surface through zero crossings). The simpler form is
    sufficient for feeding a morphometric detector and has one tunable instead
    of four. Roadmap M2 is where that assumption gets tested.
    """
    sigma_px = smoothing_radius / cellsize
    return dem - gaussian_filter(dem, sigma=sigma_px, mode="nearest")
