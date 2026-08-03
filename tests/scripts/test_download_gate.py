import pytest

from pegmatite_prospector.sources.tnm import Product
from scripts.derive_corridor import TOPAZ_POINT_WGS84, format_download_bill


def _product(name, size):
    return Product(
        title=name,
        download_url=f"https://example.invalid/{name}.laz",
        size_bytes=size,
        bbox_wgs84=(-105.16, 39.25, -105.15, 39.26),
    )


def test_the_anchor_is_topaz_point_picnic_area():
    # Verified against USGS/GNIS-derived sources: 8809 ft, Devils Head quad,
    # also known as Virgins Bath Picnic Ground. Hardcoded deliberately -- it is
    # the one input a human supplies, and it belongs somewhere reviewable.
    lon, lat = TOPAZ_POINT_WGS84
    assert lon == pytest.approx(-105.1191561)
    assert lat == pytest.approx(39.2577683)


def test_the_bill_reports_tile_count_and_total_size_in_gigabytes():
    bill = format_download_bill([_product("a", 60_000_000), _product("b", 94_000_000)], [])
    assert "2 tiles" in bill
    assert "0.15 GB" in bill


def test_the_bill_states_plainly_that_nothing_has_been_downloaded():
    # This string is the gate. Per ADR 0001 the script reports and stops, and a
    # reader must not be left wondering whether bytes already moved.
    bill = format_download_bill([_product("a", 1)], [])
    assert "no data has been downloaded" in bill.lower()


def test_missing_grid_cells_are_reported_prominently_rather_than_omitted():
    # A discovery response short of the tile grid's expectation is the
    # empty-200 failure showing up partially. Silently billing for the tiles
    # that did come back would hide it.
    bill = format_download_bill([_product("a", 1)], [(486, 4345), (487, 4345)])
    assert "2 grid cells" in bill
    assert "WARNING" in bill


def test_a_complete_response_says_so_instead_of_warning():
    bill = format_download_bill([_product("a", 1)], [])
    assert "WARNING" not in bill


def test_an_empty_product_list_does_not_report_a_zero_byte_download_as_fine():
    bill = format_download_bill([], [(486, 4345)])
    assert "WARNING" in bill
    assert "0 tiles" in bill
