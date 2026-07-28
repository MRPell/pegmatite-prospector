"""Assemble depressions, spoil, and coverage into georeferenced candidates."""

from dataclasses import dataclass

from pegmatite_prospector.detect.coverage import coverage_confidence
from pegmatite_prospector.detect.morphometry import Depression, find_depressions
from pegmatite_prospector.detect.pairing import Spoil, find_spoil


@dataclass(frozen=True)
class Candidate:
    easting: float
    northing: float
    depression: Depression
    spoil: Spoil | None
    paired: bool
    coverage_confidence: float | None


def find_candidates(dem, cellsize, transform, config, ground_return_counts=None):
    """Return georeferenced candidates for one DEM window.

    Unpaired depressions are retained rather than dropped. Pairing is strong
    evidence, not a precondition: a spoil heap can be ploughed out, eroded, or
    dumped outside the search annulus, and discarding those silently would hide
    real workings. Ranking uses `paired`; detection does not gate on it.
    """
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
        candidates.append(
            Candidate(
                easting=float(easting),
                northing=float(northing),
                depression=depression,
                spoil=spoil,
                paired=spoil is not None,
                coverage_confidence=cell_confidence,
            )
        )
    return candidates
