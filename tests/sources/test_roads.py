import json
from pathlib import Path

import pytest

from pegmatite_prospector.sources.crs import CrsMismatch
from pegmatite_prospector.sources.http import SuspiciousResponse
from pegmatite_prospector.sources.roads import (
    ROAD_SOURCE_CRS,
    MissingFieldError,
    parse_roads,
)

FIXTURE = Path(__file__).parent / "fixtures" / "usfs_roads_fsr300.json"


def _payload():
    return json.loads(FIXTURE.read_text())


def test_the_service_is_declared_to_return_wgs84():
    assert ROAD_SOURCE_CRS == "EPSG:4326"


def test_rampart_range_road_is_parsed_with_its_name_populated():
    # The trap this guards: the service's fields are lowercase, and querying
    # outFields=NAME returns ten features with every name null. That looks like
    # data, so the corridor would be derived from an unnamed road picked at
    # random. The name has to be present and non-empty.
    segments = parse_roads(_payload())
    names = {s.name for s in segments}
    assert "RAMPART RANGE" in names


def test_geometry_is_reprojected_into_the_lidar_crs():
    # Parsed output must be in EPSG:6342 metres, not degrees. Longitude near
    # Topaz Point is about -105, and UTM 13N easting there is about 486000, so
    # the magnitudes are unmistakable.
    segments = parse_roads(_payload())
    x, y = segments[0].paths[0][0]
    assert 400_000 < x < 600_000
    assert 4_000_000 < y < 4_600_000


def test_a_feature_whose_name_is_null_raises_rather_than_being_kept():
    payload = _payload()
    payload["features"][0]["attributes"]["name"] = None
    with pytest.raises(MissingFieldError, match="name"):
        parse_roads(payload)


def test_a_response_missing_the_name_field_entirely_raises():
    # Distinct from a null value: this is what an outFields typo produces.
    payload = _payload()
    del payload["features"][0]["attributes"]["name"]
    with pytest.raises(MissingFieldError, match="name"):
        parse_roads(payload)


def test_an_arcgis_error_payload_raises_rather_than_parsing_as_zero_features():
    payload = {"error": {"code": 400, "message": "Unable to complete operation"}}
    with pytest.raises(MissingFieldError, match="Unable to complete operation"):
        parse_roads(payload)


def test_paths_are_hashable_so_a_segment_can_be_used_as_a_dict_key():
    # Frozen dataclasses holding lists are a silent trap: they compare fine but
    # cannot be hashed, which only surfaces at the call site that needs a set.
    segments = parse_roads(_payload())
    assert len({segments[0], segments[0]}) == 1


def test_a_response_in_an_unexpected_crs_raises_rather_than_being_reprojected():
    # The top risk this project is built against. outSR=4326 is a request, not a
    # guarantee: if a proxy or service change returned Web Mercator, reprojecting
    # it as though it were WGS84 yields plausible-looking, confidently wrong
    # metres that nothing downstream can detect.
    payload = _payload()
    payload["spatialReference"] = {"wkid": 102100, "latestWkid": 3857}
    with pytest.raises(CrsMismatch, match="usfs roads"):
        parse_roads(payload)


def test_a_response_with_no_spatial_reference_raises():
    payload = _payload()
    del payload["spatialReference"]
    with pytest.raises(MissingFieldError, match="spatialReference"):
        parse_roads(payload)


def test_latest_wkid_is_preferred_over_the_legacy_wkid():
    # ArcGIS reports both. For 4326 they agree, so pin the preference with a case
    # where they disagree -- otherwise the choice is untested either way.
    payload = _payload()
    payload["spatialReference"] = {"wkid": 4326, "latestWkid": 3857}
    with pytest.raises(CrsMismatch, match="3857"):
        parse_roads(payload)


def test_boundary_straddling_geometry_is_accepted_rather_than_rejected():
    # An esriSpatialRelIntersects query returns a road crossing the box in full,
    # so its far vertices are legitimately outside. Measured on a real query:
    # 967 of 24,980 vertices outside, across 10 straddling features. Asserting
    # containment here rejected correct data and blocked corridor derivation.
    payload = _payload()
    tight = (-105.13, 39.25, -105.12, 39.26)
    assert parse_roads(payload, bbox_wgs84=tight)


def test_geometry_far_outside_the_bbox_still_raises():
    # The failure the check exists for: a service ignoring the filter and
    # returning everything. Its signature is a continental extent, not a
    # boundary overhang, so a vertex 30 deg away must still be rejected.
    payload = _payload()
    payload["features"][0]["geometry"]["paths"][0][0] = [-75.0, 39.25]
    with pytest.raises(SuspiciousResponse, match="spatial filter"):
        parse_roads(payload, bbox_wgs84=(-105.13, 39.25, -105.12, 39.26))
