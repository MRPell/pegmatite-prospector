import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.crs import CRS

from pegmatite_prospector.sources.crs import CrsMismatch
from pegmatite_prospector.sources.dem import DemWindow, read_window, vsicurl_url


def test_an_https_url_becomes_a_vsicurl_path():
    assert (
        vsicurl_url("https://prd-tnm.s3.amazonaws.com/x/y.tif")
        == "/vsicurl/https://prd-tnm.s3.amazonaws.com/x/y.tif"
    )


def test_an_already_wrapped_url_is_left_alone():
    # Double-wrapping produces a path GDAL accepts and then fails to open, with
    # an error that does not mention the doubling.
    wrapped = "/vsicurl/https://example.invalid/a.tif"
    assert vsicurl_url(wrapped) == wrapped


def test_a_local_path_is_not_wrapped():
    assert vsicurl_url("/tmp/local.tif") == "/tmp/local.tif"


def _write_dem(path, *, crs="EPSG:6342", cellsize=1.0):
    # 100x100 m at 1 m, lower-left at UTM 486000/4345000. Values encode row+col
    # so a misread window is detectable rather than merely wrong-looking.
    rows = cols = 100
    data = np.fromfunction(lambda r, c: r * 1000.0 + c, (rows, cols), dtype="float64")
    transform = Affine(cellsize, 0.0, 486_000.0, 0.0, -cellsize, 4_345_000.0 + rows * cellsize)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=rows,
        width=cols,
        count=1,
        dtype="float64",
        crs=CRS.from_string(crs),
        transform=transform,
    ) as dst:
        dst.write(data, 1)
    return data


def test_a_window_reads_the_requested_extent_and_reports_a_matching_transform(tmp_path):
    path = tmp_path / "dem.tif"
    _write_dem(path)
    window = read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))
    assert isinstance(window, DemWindow)
    assert window.cellsize == pytest.approx(1.0)
    assert window.values.shape == (20, 20)
    # The transform must place the window, not the whole file: its origin is the
    # window's upper-left corner. Getting this wrong georeferences every
    # candidate to the tile corner instead of its own position.
    assert window.transform.c == pytest.approx(486_010.0)
    assert window.transform.f == pytest.approx(4_345_030.0)


def test_the_transform_is_axis_aligned_and_square_as_the_detector_requires(tmp_path):
    # find_candidates rejects rotated or sheared transforms and non-square
    # pixels. Producing one here would surface as a ValueError deep in the
    # detector rather than at the read.
    path = tmp_path / "dem.tif"
    _write_dem(path)
    window = read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))
    assert window.transform.b == 0.0
    assert window.transform.d == 0.0
    assert abs(window.transform.a) == pytest.approx(abs(window.transform.e))


def test_a_raster_in_the_wrong_crs_raises_rather_than_being_read(tmp_path):
    path = tmp_path / "wrong.tif"
    _write_dem(path, crs="EPSG:4326")
    with pytest.raises(CrsMismatch):
        read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))


def test_values_come_back_as_float64_so_downstream_maths_does_not_silently_truncate(tmp_path):
    path = tmp_path / "dem.tif"
    _write_dem(path)
    window = read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))
    assert window.values.dtype == np.float64


def test_a_window_entirely_outside_the_raster_raises(tmp_path):
    path = tmp_path / "dem.tif"
    _write_dem(path)
    with pytest.raises(ValueError, match="outside"):
        read_window(str(path), (500_000.0, 4_400_000.0, 500_100.0, 4_400_100.0))
