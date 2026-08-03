"""Windowed reads from the delivered 3DEP DEM, streamed rather than downloaded.

Per ADR 0001 this project streams raster data and persists only compact
vectors. GDAL's `/vsicurl/` handler fetches just the byte ranges a window needs
from a cloud-hosted GeoTIFF, so a 20 m window costs kilobytes against a 280 MB
tile.

What comes back is shaped for `detect.find_candidates`, which is strict about
its inputs for good reason: it rejects rotated or sheared transforms and
non-square pixels, because every terrain derivative assumes an axis-aligned
grid and a single scalar cell size. Failing that check here, at the read, gives
an error naming the raster; failing it later surfaces as a ValueError deep in
the detector.
"""

from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.windows import from_bounds

from pegmatite_prospector.sources.crs import LIDAR_CRS, assert_crs


@dataclass(frozen=True)
class DemWindow:
    """One windowed elevation read, ready for `terrain/` and `detect/`."""

    values: np.ndarray
    transform: object  # affine.Affine
    cellsize: float


def vsicurl_url(https_url):
    """Wrap an HTTPS URL for GDAL's `/vsicurl/` handler, idempotently.

    Double-wrapping yields a path GDAL accepts and then fails to open, with an
    error that never mentions the doubling; local paths are passed through so
    tests and cached tiles use the same code path as the network.
    """
    if https_url.startswith("/vsicurl/"):
        return https_url
    if https_url.startswith(("http://", "https://")):
        return f"/vsicurl/{https_url}"
    return https_url


def read_window(url, bbox_utm, *, expected_crs=LIDAR_CRS):
    """Read the `bbox_utm` extent of a raster as a `DemWindow`.

    `bbox_utm` is `(minx, miny, maxx, maxy)` in the raster's own CRS. Nothing
    here reprojects the box, so `expected_crs` names what the raster must
    declare and is not a statement about the coordinates passed in: callers
    supplying `LIDAR_CRS` (EPSG:6342) coordinates against a raster declaring
    `DELIVERED_DEM_CRS` (EPSG:26913) are correct only because the two NAD83
    realizations come out numerically identical under the installed pyproj,
    which `test_the_two_nad83_realizations_agree_numerically_under_this_pyproj`
    pins. That is not licence to pass coordinates in an arbitrary frame: any
    other pairing silently reads the wrong ground.

    The raster's own CRS is asserted rather than reprojected: resampling a DEM
    to fix a datum mismatch would smooth exactly the 0.3 m microtopography this
    project hunts, so a mismatch is an error to report, not one to paper over.
    """
    with rasterio.open(vsicurl_url(url)) as src:
        assert_crs(str(src.crs), expected_crs, f"DEM {url}")

        pixel_width, pixel_height = abs(src.transform.a), abs(src.transform.e)
        if src.transform.b != 0.0 or src.transform.d != 0.0:
            raise ValueError(
                f"DEM {url} has a rotated or sheared transform "
                f"(b={src.transform.b}, d={src.transform.d}); terrain derivatives "
                "assume an axis-aligned grid"
            )
        if not np.isclose(pixel_width, pixel_height, rtol=1e-6):
            raise ValueError(
                f"DEM {url} has non-square pixels {pixel_width} x {pixel_height}; "
                "a single cellsize cannot describe them"
            )

        window = from_bounds(*bbox_utm, transform=src.transform)
        # Round to whole pixels so the returned transform lands on a cell edge.
        # A fractional offset makes the window transform disagree with the
        # source grid, and every metric attribute inherits the error.
        window = window.round_offsets().round_lengths()
        if window.width <= 0 or window.height <= 0:
            raise ValueError(f"requested window {bbox_utm} is outside DEM {url}")

        values = src.read(1, window=window, boundless=False).astype(np.float64)
        if values.size == 0:
            raise ValueError(f"requested window {bbox_utm} is outside DEM {url}")
        return DemWindow(
            values=values,
            transform=src.window_transform(window),
            cellsize=float(pixel_width),
        )


def window_around(url, easting, northing, half_width_m, *, expected_crs=LIDAR_CRS):
    """Read a square window of side `2 * half_width_m` centred on a point.

    `expected_crs` is threaded through rather than fixed, because the delivered
    1 m DEM declares `DELIVERED_DEM_CRS` while rasters this project derives from
    the point cloud declare `LIDAR_CRS`. The assertion must name whichever is
    genuinely expected at the call site; defaulting it away would turn a real
    guard into a rubber stamp.
    """
    return read_window(
        url,
        (
            easting - half_width_m,
            northing - half_width_m,
            easting + half_width_m,
            northing + half_width_m,
        ),
        expected_crs=expected_crs,
    )
