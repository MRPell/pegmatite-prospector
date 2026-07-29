"""Pit-spoil pairing.

A prospect pit has an adjacent heap of the material taken out of it. Natural
depressions -- boulder hollows, drainage sinks, karst -- generally do not. This
pairing is the main discriminator in the whole detector.

It is not a complete one. A wind-thrown tree leaves a hollow with its root plate
beside it, which is the same geometry at the same scale. Pairing does not
separate those; the size, circularity, and slope filters plus human review at
the exit gate must.
"""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from skimage.measure import regionprops

from pegmatite_prospector.terrain.relief import local_relief


@dataclass(frozen=True)
class Spoil:
    centroid_rc: tuple[float, float]
    volume_m3: float
    max_height_m: float
    distance_m: float


def find_spoil(dem, cellsize, depression, config) -> Spoil | None:
    """Return the mound best explaining `depression` as excavated, or None.

    Search is limited to an annulus around the pit, mounds are extracted from
    the local relief model, and the winner is the closest candidate whose
    volume is consistent with the hole. Volume consistency is the load-bearing
    test: proximity alone would pair a pit with any nearby hummock.
    """
    lrm = local_relief(dem, cellsize, config.smoothing_radius_m)
    pit_radius_m = depression.equivalent_diameter_m / 2.0
    search_m = config.spoil_search_radii * pit_radius_m

    rows = np.arange(dem.shape[0])[:, None]
    cols = np.arange(dem.shape[1])[None, :]
    distance_m = np.hypot(
        (rows - depression.centroid_rc[0]) * cellsize,
        (cols - depression.centroid_rc[1]) * cellsize,
    )

    mound_mask = (lrm > config.spoil_min_height_m) & (distance_m <= search_m)
    labels, count = ndimage.label(mound_mask)
    if count == 0:
        return None

    cell_area = cellsize**2
    min_separation_m = config.spoil_min_distance_radii * pit_radius_m
    best = None
    for prop in regionprops(labels):
        region = labels == prop.label
        volume_m3 = float(lrm[region].sum() * cell_area)
        ratio = volume_m3 / depression.volume_m3 if depression.volume_m3 > 0 else 0.0
        if not config.spoil_min_volume_ratio <= ratio <= config.spoil_max_volume_ratio:
            continue
        centroid = (float(prop.centroid[0]), float(prop.centroid[1]))
        separation = float(
            np.hypot(
                (centroid[0] - depression.centroid_rc[0]) * cellsize,
                (centroid[1] - depression.centroid_rc[1]) * cellsize,
            )
        )
        if separation < min_separation_m:
            continue
        candidate = Spoil(
            centroid_rc=centroid,
            volume_m3=volume_m3,
            max_height_m=float(lrm[region].max()),
            distance_m=separation,
        )
        if best is None or candidate.distance_m < best.distance_m:
            best = candidate
    return best
