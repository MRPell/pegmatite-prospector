"""Hillshade relief rendering."""

import numpy as np


def hillshade(dem, cellsize, azimuth=315.0, altitude=45.0):
    """Return illumination in 0-1 for a light source at the given angles.

    `azimuth` is degrees clockwise from north, `altitude` degrees above the
    horizon. Cast shadows are not modelled; this is local incidence only.
    """
    dz_drow, dz_dcol = np.gradient(dem, cellsize)
    slope_rad = np.arctan(np.hypot(dz_dcol, dz_drow))
    aspect_rad = np.arctan2(dz_drow, -dz_dcol)
    az_rad = np.radians(90.0 - azimuth)
    alt_rad = np.radians(altitude)
    shaded = np.sin(alt_rad) * np.cos(slope_rad) + np.cos(alt_rad) * np.sin(slope_rad) * np.cos(
        az_rad - aspect_rad
    )
    return np.clip(shaded, 0.0, 1.0)


def multi_azimuth_hillshade(dem, cellsize, azimuths=(315.0, 45.0, 135.0, 225.0), altitude=45.0):
    """Mean of hillshades from several directions.

    A single azimuth leaves features aligned with the light invisible, which
    for linear workings such as trenches and adit benches is exactly the wrong
    failure. Averaging directions removes that blind spot at the cost of
    contrast.
    """
    stack = [hillshade(dem, cellsize, az, altitude) for az in azimuths]
    return np.mean(stack, axis=0)
