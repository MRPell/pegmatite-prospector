"""Synthetic DEM builders.

Every terrain and detect test constructs its input here. Real data never enters
the test suite: fixtures would be gigabytes and `data/` is gitignored.
"""

import numpy as np


def flat(shape=(200, 200), z=2000.0):
    """A featureless DEM at constant elevation `z` metres."""
    return np.full(shape, float(z))


def _radial_distance(shape, cellsize, center_rc):
    rows = np.arange(shape[0])[:, None]
    cols = np.arange(shape[1])[None, :]
    return np.hypot((rows - center_rc[0]) * cellsize, (cols - center_rc[1]) * cellsize)


def _paraboloid(dem, cellsize, center_rc, diameter, amplitude):
    """Add a rotationally symmetric paraboloid of the given peak amplitude.

    Displacement is `amplitude` at the centre and falls smoothly to zero at the
    rim, which is what a slumped hand-dug pit or a dumped spoil pile looks like
    once it has weathered. Signed volume is 0.5 * pi * r**2 * amplitude.
    """
    radius = diameter / 2.0
    dist = _radial_distance(dem.shape, cellsize, center_rc)
    inside = dist <= radius
    out = dem.copy()
    out[inside] += amplitude * (1.0 - (dist[inside] / radius) ** 2)
    return out


def add_pit(dem, cellsize, center_rc, diameter, depth):
    """A circular depression `depth` metres deep at its centre."""
    return _paraboloid(dem, cellsize, center_rc, diameter, -abs(depth))


def add_mound(dem, cellsize, center_rc, diameter, height):
    """A circular mound `height` metres tall at its centre."""
    return _paraboloid(dem, cellsize, center_rc, diameter, abs(height))


def paraboloid_volume(diameter, amplitude):
    """Volume of the solid produced by `add_pit`/`add_mound`, in cubic metres."""
    return 0.5 * np.pi * (diameter / 2.0) ** 2 * abs(amplitude)


def add_plane(dem, cellsize, dzdx, dzdy):
    """Tilt the DEM by the given gradients, in metres of rise per metre."""
    rows = np.arange(dem.shape[0])[:, None] * cellsize
    cols = np.arange(dem.shape[1])[None, :] * cellsize
    return dem + cols * dzdx + rows * dzdy


def add_noise(dem, sigma, seed):
    """Add Gaussian noise. `seed` is required: no test may be irreproducible."""
    rng = np.random.default_rng(seed)
    return dem + rng.normal(0.0, sigma, dem.shape)
