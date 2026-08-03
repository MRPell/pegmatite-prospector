import json
from pathlib import Path

import pytest

from pegmatite_prospector.sources.crs import CrsMismatch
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
