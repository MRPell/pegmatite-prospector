from pathlib import Path

import pytest

from pegmatite_prospector.sources.crs import CrsMismatch
from pegmatite_prospector.sources.http import MissingFieldError, SuspiciousResponse
from pegmatite_prospector.sources.usmin import (
    USMIN_SOURCE_CRS,
    USMIN_TYPENAME,
    parse_usmin,
)

FIXTURE = Path(__file__).parent / "fixtures" / "usmin_points_high.xml"

# The box the desk sanity check actually queries: the Dakan Mountain and Devils
# Head quads.
SEARCH_BOX = (-105.10, 39.17, -105.02, 39.30)


def _xml():
    return FIXTURE.read_text()


def _one_point_xml(lon, lat):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"'
        ' xmlns:gml="http://www.opengis.net/gml"'
        ' xmlns:ms="http://mapserver.gis.umn.edu/mapserver">'
        "<gml:featureMember><ms:points-high>"
        "<ms:ftr_type>Prospect Pit</ms:ftr_type>"
        "<ms:topo_name>Devils Head</ms:topo_name>"
        '<ms:geometry><gml:Point srsName="EPSG:4267">'
        f"<gml:coordinates>{lon:.6f},{lat:.6f}</gml:coordinates>"
        "</gml:Point></ms:geometry>"
        "</ms:points-high></gml:featureMember>"
        "</wfs:FeatureCollection>"
    )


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


def test_the_bounded_by_envelope_corner_is_not_returned_as_the_position():
    # The recorded fixture cannot prove this. GML collapses a Box bounding a
    # single Point, so its corner equals the point exactly and first-vs-last
    # selection is indistinguishable. This synthetic member puts the envelope
    # corner 77 km from the point, so an implementation taking the FIRST
    # coordinates element returns the corner and fails outright.
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"'
        ' xmlns:gml="http://www.opengis.net/gml"'
        ' xmlns:ms="http://mapserver.gis.umn.edu/mapserver">'
        "<gml:featureMember>"
        "<ms:points-high>"
        '<gml:boundedBy><gml:Box srsName="EPSG:4267">'
        "<gml:coordinates>-106.000000,38.000000 -104.000000,40.000000</gml:coordinates>"
        "</gml:Box></gml:boundedBy>"
        "<ms:ftr_type>Prospect Pit</ms:ftr_type>"
        '<ms:geometry><gml:Point srsName="EPSG:4267">'
        "<gml:coordinates>-105.119156,39.257768</gml:coordinates>"
        "</gml:Point></ms:geometry>"
        "</ms:points-high>"
        "</gml:featureMember>"
        "</wfs:FeatureCollection>"
    )
    features = parse_usmin(xml)
    assert len(features) == 1
    # The point converts to easting 489670 / northing 4345387; the envelope
    # corner would land at 412150 / 4206287, so the bounds cannot be satisfied
    # by the wrong element.
    assert 489_000 < features[0].easting < 490_500
    assert 4_344_000 < features[0].northing < 4_347_000


def test_a_per_feature_srs_that_disagrees_with_the_collection_is_caught():
    # Every declared srsName is asserted, not only the first. Replacing the LAST
    # occurrence leaves the collection-level envelope declaring EPSG:4267, so a
    # first-match-only check would pass this and miss the migrated feature.
    parts = _xml().rsplit('srsName="EPSG:4267"', 1)
    xml = 'srsName="EPSG:4269"'.join(parts)
    with pytest.raises(CrsMismatch, match="4269"):
        parse_usmin(xml)


def test_a_point_far_outside_the_requested_bbox_raises():
    # The failure this guards is the one measured on this very host: the sibling
    # MRDS endpoint silently ignored a bbox parameter and served the entire 697 MB
    # national dataset. An unfiltered USMIN response parses perfectly well, so
    # without this the desk sanity check would bury the 11 real Colorado features
    # under tens of thousands of national rows and still exit 0.
    xml = _one_point_xml(-118.2437, 34.0522)
    with pytest.raises(SuspiciousResponse, match="usmin"):
        parse_usmin(xml, bbox_wgs84=SEARCH_BOX)


def test_a_point_just_outside_the_bbox_by_less_than_the_datum_shift_is_accepted():
    # The caller states the box in WGS84; the service applies it in NAD27. That
    # ~30 m (~0.0003 deg) difference legitimately puts an edge feature just
    # outside the box as stated, so the check allows 0.01 deg. 0.005 deg west of
    # the western edge must pass.
    xml = _one_point_xml(SEARCH_BOX[0] - 0.005, 39.25)
    assert len(parse_usmin(xml, bbox_wgs84=SEARCH_BOX)) == 1


def test_a_response_carrying_features_but_no_srs_at_all_raises():
    # Absent is as dangerous as wrong. The empty collection stays exempt because
    # it has no coordinates to mis-convert.
    xml = _xml().replace(' srsName="EPSG:4267"', "")
    with pytest.raises(MissingFieldError, match="no srsName"):
        parse_usmin(xml)
