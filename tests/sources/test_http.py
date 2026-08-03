import pytest

from pegmatite_prospector.sources.http import (
    SuspiciousResponse,
    assert_within_bbox,
    classify_status,
)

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


def test_success_statuses_classify_as_ok():
    assert classify_status(200) == "ok"
    assert classify_status(204) == "ok"


def test_transient_statuses_classify_as_retry():
    for code in (429, 500, 502, 503, 504):
        assert classify_status(code) == "retry"


def test_permanent_client_errors_are_fatal_rather_than_retried():
    # The bug this guards: raise_for_status() was called inside the try that
    # catches RequestException, and HTTPError subclasses RequestException, so
    # every 404 was swallowed and retried through the full backoff before being
    # reported. A permanent error must be fatal on the first attempt.
    for code in (400, 401, 403, 404, 410):
        assert classify_status(code) == "fatal"


def test_a_501_is_fatal_because_it_will_not_become_implemented_on_retry():
    # A 5xx, but not transient, so it must not be in the retry set.
    assert classify_status(501) == "fatal"


def test_a_redirect_is_not_fatal():
    # requests follows redirects by default, so a 3xx arriving here is unusual;
    # classifying it fatal would turn a followed redirect into an error.
    assert classify_status(302) == "ok"
