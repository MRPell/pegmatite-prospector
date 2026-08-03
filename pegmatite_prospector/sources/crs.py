"""Coordinate reference systems at the network boundary.

Silent CRS mismatch is this project's top risk: it produces confidently wrong
answers rather than errors, in a workflow joining eight-plus sources whose
native systems disagree. So every adapter states the CRS it expects, asserts it
against what arrived, and converts explicitly. There is no implicit handling
anywhere, and no adapter is permitted to pass coordinates upward in anything
other than `LIDAR_CRS`.
"""

from functools import cache

from pyproj import Transformer

# NAD83(2011) / UTM zone 13N. The CRS of CO_ArapahoRooseveltPikeNF_D23, and the
# only projected system anything above `sources/` is allowed to see.
LIDAR_CRS = "EPSG:6342"
# Geographic. What most REST services return, and what the GPX spec mandates.
WGS84 = "EPSG:4326"
# NAD27. USMIN's WFS still publishes this; the offset from NAD83 in Colorado is
# tens of metres, against a target 2 m across.
NAD27 = "EPSG:4267"
# What USGS actually delivers for the derived 1 m DEM: NAD83 / UTM 13N, the 1986
# realization -- NOT the NAD83(2011) realization the point-cloud metadata
# declares. Verified by reading tile headers: every CO_ArapahoRooseveltPikeNF_D23
# 1 m tile reports EPSG:26913.
#
# With no NADCON5 grids installed, pyproj treats the two realizations as
# numerically identical -- measured 0.000 m offset at Topaz Point -- so no
# resampling is required and none is performed. This constant exists so the
# boundary assertion can name the value the service really sends, rather than
# being relaxed to accept whatever arrives. The distinction matters: the guard
# should keep failing on an unexpected CRS, and 26913 is not unexpected.
DELIVERED_DEM_CRS = "EPSG:26913"


class CrsMismatch(ValueError):
    """A source returned coordinates in a system its adapter did not expect."""


def assert_crs(actual, expected, what):
    """Raise unless `actual` is the CRS `what` was declared to return.

    Deliberately a string comparison rather than a `pyproj.CRS` equality test.
    An adapter declares the exact authority code it was written against, and a
    service quietly switching to an equivalent-but-different code is precisely
    the change we want to hear about rather than absorb.
    """
    if actual != expected:
        raise CrsMismatch(f"{what} returned {actual}, expected {expected}")


@cache
def _transformer(src, dst):
    # Building a Transformer costs milliseconds and adapters call this per
    # feature. `always_xy` forces lon,lat / easting,northing ordering rather
    # than the authority-declared axis order, which for EPSG:4326 is lat,lon --
    # a silent coordinate swap if left to the default.
    return Transformer.from_crs(src, dst, always_xy=True)


def reproject(xs, ys, src, dst):
    """Convert coordinate sequences from `src` to `dst`, returning lists.

    Returns `(xs, ys)` in `dst` axis order: longitude/easting first. Same-CRS
    conversion is short-circuited rather than round-tripped through pyproj: it
    avoids building a transformer for a no-op, and it makes the identity case
    exact by construction rather than by the behaviour of whichever pyproj
    version happens to be installed.
    """
    if len(xs) != len(ys):
        raise ValueError(f"xs and ys must be the same length, got {len(xs)} and {len(ys)}")
    if src == dst:
        return list(xs), list(ys)
    out_xs, out_ys = _transformer(src, dst).transform(list(xs), list(ys))
    return list(out_xs), list(out_ys)
