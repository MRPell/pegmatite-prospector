import pytest

from pegmatite_prospector.sources.http import SuspiciousResponse, assert_within_bbox

DENVER_BOX = (-105.2, 39.2, -105.0, 39.3)


def test_points_inside_the_requested_box_pass():
    assert assert_within_bbox([(-105.1, 39.25), (-105.15, 39.28)], DENVER_BOX, "roads") is None


def test_a_point_outside_the_requested_box_raises():
    # This is the MRDS trap: mrdata.usgs.gov/mrds/mrds.json silently ignored a
    # bbox parameter and served the entire national dataset. Nothing downstream
    # could tell. Every adapter that passes a bbox has to verify it was honoured.
    with pytest.raises(SuspiciousResponse, match="mrds"):
        assert_within_bbox([(-105.1, 39.25), (-120.0, 45.0)], DENVER_BOX, "mrds")


def test_the_error_reports_how_many_points_fell_outside():
    # A single stray point is a boundary rounding artefact; thousands means the
    # filter was ignored. The count is the thing that distinguishes them, so it
    # belongs in the message.
    with pytest.raises(SuspiciousResponse, match="3 of 4"):
        assert_within_bbox(
            [(-105.1, 39.25), (-120.0, 45.0), (0.0, 0.0), (10.0, 10.0)],
            DENVER_BOX,
            "mrds",
        )


def test_an_empty_point_sequence_passes_rather_than_dividing_by_zero():
    # Emptiness is tnm.py's problem to adjudicate, not this function's. Here it
    # must simply not crash.
    assert assert_within_bbox([], DENVER_BOX, "roads") is None


def test_a_point_exactly_on_the_boundary_is_inside():
    assert assert_within_bbox([(-105.2, 39.2), (-105.0, 39.3)], DENVER_BOX, "roads") is None
