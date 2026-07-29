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
    # Mean slope of the ground ring around the depression, not of the depression
    # itself.
    mean_slope_deg: float


def _ground_slope_deg(slope, labels, prop, annulus_px):
    """Mean slope over the ring of unlabelled ground around one depression.

    Excluding every labelled cell, not just this depression's own, keeps a
    neighbouring pit's walls out of the average. Where a neighbour sits within
    the ring the average is drawn from the ground that remains, so it biases
    toward whichever side is open rather than reporting nothing.

    The ring is never empty. `ndimage.label` is 4-connected, so every cell
    orthogonally adjacent to the region is unlabelled by construction, and a
    one-iteration dilation already reaches it. Those cells fall outside the
    array only for a region touching the border, which `fill_depressions`
    cannot produce: it seeds the border from the DEM itself, making border
    depth identically zero, so no border cell ever enters `mask`.

    Work is confined to the depression's bounding box plus the ring width. A
    full-array dilation per depression costs several times more on a tile-sized
    DEM and yields the same answer.
    """
    rows, cols = prop.slice
    window = (
        slice(max(0, rows.start - annulus_px), min(labels.shape[0], rows.stop + annulus_px)),
        slice(max(0, cols.start - annulus_px), min(labels.shape[1], cols.stop + annulus_px)),
    )
    local_labels = labels[window]
    region = local_labels == prop.label
    annulus = ndimage.binary_dilation(region, iterations=annulus_px) & (local_labels == 0)
    return float(slope[window][annulus].mean())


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
    # At least one cell: scipy reads `iterations=0` as "dilate to convergence",
    # which would flood the window and average slope over the whole scene.
    annulus_px = max(1, round(config.slope_annulus_m / cellsize))
    results = []
    for prop in regionprops(labels):
        area_m2 = prop.area * cell_area
        equivalent_diameter_m = prop.equivalent_diameter_area * cellsize
        if not config.min_diameter_m <= equivalent_diameter_m <= config.max_diameter_m:
            continue
        elongation = (
            prop.axis_minor_length / prop.axis_major_length if prop.axis_major_length > 0 else 0.0
        )
        if elongation < config.min_elongation:
            continue
        mean_slope = _ground_slope_deg(slope, labels, prop, annulus_px)
        if mean_slope > config.max_slope_deg:
            continue
        region = labels == prop.label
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
