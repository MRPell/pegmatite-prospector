"""Assemble depressions, spoil, and coverage into georeferenced candidates."""

from dataclasses import dataclass
from math import isclose

from pegmatite_prospector.detect.coverage import coverage_confidence
from pegmatite_prospector.detect.morphometry import Depression, find_depressions
from pegmatite_prospector.detect.pairing import Spoil, find_spoil

# Tolerance on cellsize against the transform's pixel size, relative. Wide
# enough to absorb the ~1e-12 drift of composing windowed-read transforms, and
# still sub-micron on a 0.5 m grid, so nothing large enough to bias a metric
# attribute can slip through. Exact equality would false-alarm on legitimate
# transforms; this is not a calibration threshold and does not belong in
# `DetectConfig` with the ones that are.
_PIXEL_SIZE_RTOL = 1e-6


@dataclass(frozen=True)
class Candidate:
    easting: float
    northing: float
    depression: Depression
    spoil: Spoil | None
    paired: bool
    coverage_confidence: float | None
    # `Spoil.centroid_rc` is tile-local, so once tiles are stitched the spoil
    # position is unrecoverable without the originating transform. The
    # discriminator is "pit *with adjacent spoil*", which makes the heap
    # field-navigable information, so georeference it here where the transform
    # is in hand. None on an unpaired candidate, matching `spoil`.
    spoil_easting: float | None
    spoil_northing: float | None


def find_candidates(dem, cellsize, transform, config, ground_return_counts=None):
    """Return georeferenced candidates for one DEM window.

    Unpaired depressions are retained rather than dropped. Pairing is strong
    evidence, not a precondition: a spoil heap can be ploughed out, eroded, or
    dumped outside the search annulus, and discarding those silently would hide
    real workings. Ranking uses `paired`; detection does not gate on it.

    Raises `ValueError` on inconsistent inputs. This is the seam where three
    independently-sourced things meet -- a windowed DEM read, a separately
    derived ground-count raster, and an affine transform -- and every
    inconsistency between them yields a confidently wrong answer rather than a
    failure: a mismatched counts array reads confidence from the wrong cell, and
    a cellsize disagreeing with the transform gives correct eastings beside
    metric attributes scaled by the ratio. Nothing downstream can detect either.
    """
    if ground_return_counts is not None and ground_return_counts.shape != dem.shape:
        raise ValueError(
            f"ground_return_counts shape {ground_return_counts.shape} does not match "
            f"DEM shape {dem.shape}"
        )
    # Rejected before the pixel-size checks because those read `a` and `e` as the
    # pixel dimensions, which holds only on an axis-aligned grid. Under rotation
    # the true width is `hypot(a, d)` while `abs(a)` is that scaled by the cosine
    # of the rotation, so the checks below would reject the correct cellsize and
    # accept one wrong by that factor -- scaling every metric attribute. Every
    # terrain derivative also assumes axis alignment, taking gradients along rows
    # and columns against a scalar cellsize.
    if transform.b != 0.0 or transform.d != 0.0:
        raise ValueError(
            f"transform is rotated or sheared (b={transform.b}, d={transform.d}); "
            "terrain derivatives assume an axis-aligned grid"
        )
    # `e` is negative on a north-up raster, so compare magnitudes. Both axes are
    # checked: a transform whose pixels are not square cannot be described by a
    # single cellsize at all, and comparing only `a` would accept it.
    pixel_width, pixel_height = abs(transform.a), abs(transform.e)
    if not isclose(pixel_width, pixel_height, rel_tol=_PIXEL_SIZE_RTOL):
        raise ValueError(
            f"transform pixels are not square: {pixel_width} x {pixel_height}; "
            "a single cellsize cannot describe them"
        )
    if not isclose(cellsize, pixel_width, rel_tol=_PIXEL_SIZE_RTOL):
        raise ValueError(f"cellsize {cellsize} does not match transform pixel size {pixel_width}")

    confidence = (
        coverage_confidence(ground_return_counts, cellsize, config)
        if ground_return_counts is not None
        else None
    )

    candidates = []
    for depression in find_depressions(dem, cellsize, config):
        spoil = find_spoil(dem, cellsize, depression, config)
        row, col = depression.centroid_rc
        easting, northing = transform * (col, row)
        cell_confidence = (
            float(confidence[round(row), round(col)]) if confidence is not None else None
        )
        if spoil is not None:
            spoil_easting, spoil_northing = transform * (spoil.centroid_rc[1], spoil.centroid_rc[0])
        else:
            spoil_easting, spoil_northing = None, None
        candidates.append(
            Candidate(
                easting=float(easting),
                northing=float(northing),
                depression=depression,
                spoil=spoil,
                paired=spoil is not None,
                coverage_confidence=cell_confidence,
                spoil_easting=None if spoil_easting is None else float(spoil_easting),
                spoil_northing=None if spoil_northing is None else float(spoil_northing),
            )
        )
    return candidates
