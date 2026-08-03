from pegmatite_prospector.detect.candidates import Candidate
from pegmatite_prospector.detect.morphometry import Depression
from scripts.sanity_check_mapped_features import (
    format_sanity_report,
    nearest_candidate_distance,
)


def _candidate(easting, northing):
    """A real Candidate at a given position. No test doubles.

    `nearest_candidate_distance` reads only the position, but both dataclasses
    are plain and frozen, so constructing genuine ones costs a few lines and
    keeps the test honest about the type it consumes -- and it fails loudly if
    either dataclass gains a required field.
    """
    return Candidate(
        easting=easting,
        northing=northing,
        depression=Depression(
            label=1,
            centroid_rc=(10.0, 10.0),
            area_m2=4.0,
            max_depth_m=0.4,
            volume_m3=1.0,
            equivalent_diameter_m=2.3,
            elongation=0.9,
            mean_slope_deg=8.0,
        ),
        spoil=None,
        paired=False,
        coverage_confidence=None,
        spoil_easting=None,
        spoil_northing=None,
    )


def test_nearest_distance_is_none_when_nothing_was_detected():
    assert nearest_candidate_distance([], 486_000.0, 4_345_000.0) is None


def test_nearest_distance_picks_the_closest_candidate():
    candidates = [_candidate(486_030.0, 4_345_000.0), _candidate(486_010.0, 4_345_000.0)]
    assert nearest_candidate_distance(candidates, 486_000.0, 4_345_000.0) == 10.0


def test_the_report_states_that_a_hit_is_not_validation():
    # The asymmetry is the whole point of this check, and a reader six months
    # from now will have only this output. It has to carry its own caveat.
    report = format_sanity_report(
        [
            {
                "feature_type": "Open Pit Mine",
                "quad_name": "Dakan Mountain",
                "easting": 486_000.0,
                "northing": 4_345_000.0,
                "n_candidates": 3,
                "nearest_m": 12.4,
                "note": "",
            }
        ]
    )
    lowered = report.lower()
    assert "cannot" in lowered
    assert "broken" in lowered


def test_a_feature_with_no_candidates_is_flagged_rather_than_listed_quietly():
    report = format_sanity_report(
        [
            {
                "feature_type": "Open Pit Mine",
                "quad_name": "Devils Head",
                "easting": 486_000.0,
                "northing": 4_345_000.0,
                "n_candidates": 0,
                "nearest_m": None,
                "note": "",
            }
        ]
    )
    assert "NO DETECTION" in report


def test_the_report_summarises_how_many_features_produced_nothing():
    rows = [
        {
            "feature_type": "a",
            "quad_name": "q",
            "easting": 1.0,
            "northing": 2.0,
            "n_candidates": 0,
            "nearest_m": None,
            "note": "",
        },
        {
            "feature_type": "b",
            "quad_name": "q",
            "easting": 1.0,
            "northing": 2.0,
            "n_candidates": 2,
            "nearest_m": 5.0,
            "note": "",
        },
    ]
    assert "1 of 2" in format_sanity_report(rows)


def test_an_empty_row_list_reports_that_no_features_were_testable():
    assert "no features" in format_sanity_report([]).lower()
