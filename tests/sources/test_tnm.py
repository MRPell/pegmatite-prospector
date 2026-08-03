import json
from pathlib import Path

import pytest

from pegmatite_prospector.sources.http import MissingFieldError, SourceUnavailable
from pegmatite_prospector.sources.tnm import (
    LIDAR_PROJECT,
    TNM_SOURCE_CRS,
    Product,
    missing_cells,
    parse_products,
    products_for_project,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _lpc():
    return json.loads((FIXTURES / "tnm_lpc_response.json").read_text())


def test_the_service_is_declared_to_return_wgs84():
    assert TNM_SOURCE_CRS == "EPSG:4326"


def test_products_carry_a_download_url_a_size_and_an_extent():
    products = parse_products(_lpc())
    assert products
    for product in products:
        assert product.download_url.startswith("https://")
        assert product.size_bytes > 0
        minx, miny, maxx, maxy = product.bbox_wgs84
        assert minx < maxx and miny < maxy


def test_an_empty_200_with_no_total_key_raises_rather_than_reporting_no_tiles():
    # The trap: TNM returned HTTP 200, no error field, zero items, for a bbox
    # that had given 160 tiles twenty minutes earlier -- three times running.
    # Read as data that means "no lidar here", which would silently shrink the
    # AOI and report clean coverage over ground never examined.
    payload = json.loads((FIXTURES / "tnm_empty_200.json").read_text())
    with pytest.raises(SourceUnavailable, match="ambiguous"):
        parse_products(payload)


def test_an_explicit_zero_total_is_accepted_as_a_genuine_empty_result():
    # The discriminator is the presence of `total`. A service that answers
    # "zero" is answering; one that omits the count has not.
    assert parse_products({"total": 0, "items": []}) == []


def test_a_total_present_but_items_missing_raises():
    # A missing field, not an unreachable service: the distinction the two error
    # types carry, since the service plainly answered.
    with pytest.raises(MissingFieldError, match="items"):
        parse_products({"total": 5})


def _item(**overrides):
    item = {
        "title": "USGS 1 Meter 13 x48y435 CO_ArapahoRooseveltPikeNF_D23",
        "downloadURL": "https://example.invalid/a.tif",
        "sizeInBytes": 128_000_000,
        "boundingBox": {"minX": -105.16, "minY": 39.25, "maxX": -105.15, "maxY": 39.26},
    }
    item.update(overrides)
    return {"total": 1, "items": [item]}


def test_an_item_with_no_bounding_box_raises_naming_the_tile():
    # A silent default here is worse than it looks: (0, 0, 0, 0) passes the
    # geographic magnitude check, because zero is in range for both longitude and
    # latitude. So the tile would be placed in the Gulf of Guinea and reported as
    # covering nothing, with no error anywhere.
    payload = _item()
    del payload["items"][0]["boundingBox"]
    with pytest.raises(MissingFieldError, match="CO_ArapahoRooseveltPikeNF_D23"):
        parse_products(payload)


def test_an_item_whose_bounding_box_values_are_not_numeric_raises():
    payload = _item(boundingBox={"minX": "west", "minY": "south", "maxX": "east", "maxY": "north"})
    with pytest.raises(MissingFieldError, match="boundingBox"):
        parse_products(payload)


def test_an_item_with_no_size_raises_rather_than_billing_zero_bytes():
    # The size is the entire content of the human approval gate. Defaulting it to
    # zero understates the download bill, which is the one number a reviewer is
    # being asked to approve.
    payload = _item()
    del payload["items"][0]["sizeInBytes"]
    with pytest.raises(MissingFieldError, match="sizeInBytes"):
        parse_products(payload)


def test_an_item_whose_size_is_not_numeric_raises():
    payload = _item(sizeInBytes="unknown")
    with pytest.raises(MissingFieldError, match="sizeInBytes"):
        parse_products(payload)


def test_a_product_extent_in_metres_rather_than_degrees_raises():
    # TNM publishes no CRS field -- `extent` is the literal string "Varies" -- so
    # an authority-code assertion is impossible here. The magnitude check is the
    # strongest guarantee this API affords: projected easting lands in the
    # hundreds of thousands, far outside the geographic range.
    payload = {
        "total": 1,
        "items": [
            {
                "title": "projected by mistake",
                "downloadURL": "https://example.invalid/a.laz",
                "sizeInBytes": 1,
                "boundingBox": {
                    "minX": 486000.0,
                    "minY": 4345000.0,
                    "maxX": 487000.0,
                    "maxY": 4346000.0,
                },
            }
        ],
    }
    with pytest.raises(SourceUnavailable, match="geographic frame"):
        parse_products(payload)


def test_missing_cells_reports_grid_cells_no_product_covers():
    # The independent expectation that gives the empty-200 guard teeth: if
    # discovery returns fewer tiles than the 1 km grid predicts, the shortfall
    # is named rather than absorbed.
    covered = Product(
        title="one tile",
        download_url="https://example.invalid/a.laz",
        size_bytes=1,
        bbox_wgs84=(-105.1623, 39.2542, -105.1507, 39.2632),
    )
    # A 2x1 km bbox in UTM, of which the product above covers roughly half.
    gaps = missing_cells([covered], (486_000.0, 4_345_000.0, 488_000.0, 4_346_000.0))
    assert gaps
    assert all(isinstance(cell, tuple) and len(cell) == 2 for cell in gaps)


def test_missing_cells_is_empty_when_every_cell_is_covered():
    covering = Product(
        title="wide",
        download_url="https://example.invalid/b.laz",
        size_bytes=1,
        bbox_wgs84=(-106.0, 39.0, -104.0, 40.0),
    )
    assert missing_cells([covering], (486_000.0, 4_345_000.0, 487_000.0, 4_346_000.0)) == []


def test_only_the_named_acquisition_is_kept():
    # TNM filters by product type, not project, so a corridor query returns every
    # overlapping acquisition. Measured on the real corridor: 18 D23 tiles plus 18
    # tiles of a 2016 acquisition the parent spec rejects as materially weaker.
    wanted = Product(
        title="USGS Lidar Point Cloud CO_ArapahoRooseveltPikeNF_D23 48904342",
        download_url="https://example.invalid/a.laz",
        size_bytes=128_000_000,
        bbox_wgs84=(-105.16, 39.25, -105.15, 39.26),
    )
    unwanted = Product(
        title="USGS Lidar Point Cloud CO_Central_and_WesternCO_2016_A16 48904342",
        download_url="https://example.invalid/b.laz",
        size_bytes=66_000_000,
        bbox_wgs84=(-105.16, 39.25, -105.15, 39.26),
    )
    kept = products_for_project([wanted, unwanted], LIDAR_PROJECT)
    assert kept == [wanted]


def test_the_committed_project_is_the_ql1_acquisition_the_design_requires():
    # Changing this is a design decision, not a tuning tweak: the whole
    # calibration-transfer argument rests on a single acquisition.
    assert LIDAR_PROJECT == "CO_ArapahoRooseveltPikeNF_D23"


def test_an_empty_project_filter_is_rejected_rather_than_keeping_everything():
    with pytest.raises(ValueError, match="non-empty"):
        products_for_project([], "")
