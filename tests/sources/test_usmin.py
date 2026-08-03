from pathlib import Path

import pytest

from pegmatite_prospector.sources.crs import CrsMismatch
from pegmatite_prospector.sources.usmin import (
    USMIN_SOURCE_CRS,
    USMIN_TYPENAME,
    parse_usmin,
)

FIXTURE = Path(__file__).parent / "fixtures" / "usmin_points_high.xml"


def _xml():
    return FIXTURE.read_text()


def test_the_service_is_declared_to_publish_nad27():
    # Not a preference -- a measured hazard. USMIN serves EPSG:4267 while the
    # lidar is EPSG:6342, and the offset in Colorado is tens of metres against
    # a 2 m target. A "recall hit" without this conversion is coincidence.
    assert USMIN_SOURCE_CRS == "EPSG:4267"


def test_the_typename_is_the_one_the_service_actually_accepts():
    # typeName=points is rejected outright: the service publishes points-high,
    # points-low, and polygons.
    assert USMIN_TYPENAME == "points-high"


def test_features_are_parsed_with_type_and_provenance():
    features = parse_usmin(_xml())
    assert len(features) == 3
    for feature in features:
        assert feature.feature_type
        assert feature.quad_name


def test_coordinates_are_converted_out_of_nad27_into_the_lidar_crs():
    features = parse_usmin(_xml())
    # UTM 13N metres, not degrees.
    assert 300_000 < features[0].easting < 700_000
    assert 4_000_000 < features[0].northing < 4_600_000


def test_a_response_declaring_a_different_srs_raises():
    # If the service silently migrates to NAD83 the conversion becomes a
    # double-shift, moving every point the wrong way by the same tens of
    # metres. That must fail loudly rather than quietly re-break.
    xml = _xml().replace('srsName="EPSG:4267"', 'srsName="EPSG:4269"')
    with pytest.raises(CrsMismatch, match="usmin"):
        parse_usmin(xml)


def test_the_bounded_by_envelope_is_not_mistaken_for_a_feature_position():
    # Each featureMember carries a two-coordinate boundedBy envelope before its
    # one-coordinate point. Taking the first coordinate element yields the
    # envelope corner instead of the feature, displacing it by up to a tile.
    features = parse_usmin(_xml())
    assert len({(f.easting, f.northing) for f in features}) == len(features)


def test_an_empty_feature_collection_parses_as_no_features():
    # Genuinely meaningful here, unlike TNM: the Devils Head corridor really
    # does contain zero USMIN features, and that is a finding rather than a
    # failure.
    empty = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs">'
        "</wfs:FeatureCollection>"
    )
    assert parse_usmin(empty) == []
