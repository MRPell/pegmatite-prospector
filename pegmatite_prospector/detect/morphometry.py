"""Morphometric filtering of closed depressions."""

from dataclasses import dataclass

from scipy import ndimage
from skimage.measure import regionprops

from pegmatite_prospector.detect.depressions import depression_depth
from pegmatite_prospector.terrain.slope import slope_degrees


@dataclass(frozen=True)
class Depression:
    label: int
    centroid_rc: tuple[float, float]
    area_m2: float
    max_depth_m: float
    volume_m3: float
    equivalent_diameter_m: float
    elongation: float
    mean_slope_deg: float


def find_depressions(dem, cellsize, config):
    """Return depressions passing every morphometric filter in `config`.

    Filters are applied as a conjunction, so a candidate must satisfy all of
    them. Anything rejected here is invisible to every later stage, which is
    why the thresholds are deliberately permissive: pairing in the next task
    is the discriminator, not this.
    """
    depth = depression_depth(dem)
    slope = slope_degrees(dem, cellsize)
    mask = depth > config.min_depth_m
    labels, count = ndimage.label(mask)
    if count == 0:
        return []

    cell_area = cellsize**2
    results = []
    for prop in regionprops(labels):
        area_m2 = prop.area * cell_area
        equivalent_diameter_m = prop.equivalent_diameter_area * cellsize
        if not config.min_diameter_m <= equivalent_diameter_m <= config.max_diameter_m:
            continue
        elongation = (
            prop.axis_minor_length / prop.axis_major_length
            if prop.axis_major_length > 0
            else 0.0
        )
        if elongation < config.min_elongation:
            continue
        region = labels == prop.label
        mean_slope = float(slope[region].mean())
        if mean_slope > config.max_slope_deg:
            continue
        results.append(
            Depression(
                label=prop.label,
                centroid_rc=(float(prop.centroid[0]), float(prop.centroid[1])),
                area_m2=float(area_m2),
                max_depth_m=float(depth[region].max()),
                volume_m3=float(depth[region].sum() * cell_area),
                equivalent_diameter_m=float(equivalent_diameter_m),
                elongation=float(elongation),
                mean_slope_deg=mean_slope,
            )
        )
    return results
