"""USMIN prospect- and mine-related features, from the mrdata WFS.

Mapped workings serve two purposes: a coarse cross-check that the detector
fires at all, and context for placing survey transects. They are *not* scored
as recall ground truth. Two independent reasons: the points are digitised from
1:24,000 topographic sheets, so a point is a plus-or-minus 12-40 m circle
against a 2 m target; and near Devil's Head the mapped features are open pit
mines and quarries, tens to hundreds of metres across, with no
pit-and-adjacent-spoil signature to exercise the discriminator.

Two traps, both silent:

- The service publishes **EPSG:4267 (NAD27)** while the lidar is EPSG:6342.
  In Colorado that is tens of metres. Asserted, then converted.
- Each `featureMember` carries a two-coordinate `boundedBy` envelope *before*
  its one-coordinate point. Taking the first `<gml:coordinates>` element yields
  an envelope corner rather than the feature.
"""

import re
from dataclasses import dataclass

from pegmatite_prospector.sources.crs import LIDAR_CRS, NAD27, assert_crs, reproject
from pegmatite_prospector.sources.http import MissingFieldError, assert_within_bbox, get_text

USMIN_URL = "https://mrdata.usgs.gov/services/usmin"
USMIN_SOURCE_CRS = NAD27
# The service rejects `points`. It publishes points-high, points-low, and
# polygons; points-high and points-low returned identical counts on every
# bounding box tested, and points-high is the higher-confidence set.
USMIN_TYPENAME = "points-high"

# Slack allowed when checking that the service honoured the bbox. The caller
# supplies WGS84 while the service applies the box in its own NAD27 frame, and in
# Colorado that datum difference is about 30 m -- roughly 0.0003 deg. So 0.01 deg
# is an order of magnitude of headroom on the only legitimate reason a returned
# point can sit outside the requested box, while staying four orders of magnitude
# below the continental span an unfiltered national response would show.
#
# Near-containment rather than the overhang test roads.py uses: a road crossing
# the boundary is legitimately returned in full, but a point has no extent and
# cannot straddle anything, so nothing correct reaches far outside the box.
_BBOX_DATUM_ALLOWANCE_DEG = 0.01

_MEMBER = "<gml:featureMember>"
_COORDS = re.compile(r"<gml:coordinates[^>]*>([^<]+)</gml:coordinates>")
_SRS = re.compile(r'srsName="([^"]+)"')


def _field(member, tag):
    match = re.search(rf"<ms:{tag}>([^<]*)</ms:{tag}>", member)
    return match.group(1) if match else ""


@dataclass(frozen=True)
class MineFeature:
    """One mapped mine or prospect symbol, position in `LIDAR_CRS` metres."""

    feature_type: str
    easting: float
    northing: float
    quad_name: str
    quad_date: str
    county: str


def parse_usmin(xml, *, bbox_wgs84=None):
    """Convert a WFS GetFeature response into `MineFeature`s in `LIDAR_CRS`.

    An empty collection parses as an empty list, which is a real answer here:
    the Devils Head corridor genuinely contains no USMIN features, and that is
    a finding rather than a failure.

    Passing `bbox_wgs84` additionally verifies the service honoured the spatial
    filter. This host was observed serving the entire national dataset for a
    bbox query on its sibling MRDS endpoint, and an unfiltered USMIN response
    parses cleanly -- tens of thousands of rows that bury the handful of real
    local features while every caller exits successfully.
    """
    members = xml.split(_MEMBER)[1:]

    # Assert *every* declared srsName, not just the first. The first in the
    # document is the collection-level `boundedBy` envelope, so checking only
    # that one would miss a single feature whose own geometry had migrated --
    # and one silently double-shifted point is exactly the failure this guard
    # exists to prevent.
    declared = set(_SRS.findall(xml))
    if members and not declared:
        # Absent is as dangerous as wrong: with no declaration, converting as
        # though the source were NAD27 shifts every point by tens of metres if
        # the service has quietly migrated. An empty collection is exempt
        # because it carries no coordinates to mis-convert, which is what keeps
        # the "zero features is a finding, not a failure" behaviour intact.
        raise MissingFieldError(
            "usmin returned features with no srsName anywhere; the source datum cannot be "
            "verified, and assuming NAD27 would silently shift every point if the service "
            "has migrated"
        )
    for srs in sorted(declared):
        assert_crs(srs, USMIN_SOURCE_CRS, "usmin")

    features = []
    raw_points = []
    for member in members:
        # Take the last single-pair coordinates element. Each member emits its
        # boundedBy envelope (two space-separated pairs) before the point.
        points = [c for c in _COORDS.findall(member) if len(c.split()) == 1]
        if not points:
            continue
        lon, lat = (float(v) for v in points[-1].split(","))
        # Kept pre-reprojection: the bbox check below is against the box as the
        # caller stated it, in degrees, so comparing converted metres to it would
        # be a unit mismatch that always fails.
        raw_points.append((lon, lat))
        xs, ys = reproject([lon], [lat], USMIN_SOURCE_CRS, LIDAR_CRS)
        features.append(
            MineFeature(
                feature_type=_field(member, "ftr_type"),
                easting=xs[0],
                northing=ys[0],
                quad_name=_field(member, "topo_name"),
                quad_date=_field(member, "topo_date"),
                county=_field(member, "county"),
            )
        )

    if bbox_wgs84 is not None:
        minx, miny, maxx, maxy = bbox_wgs84
        grown_bbox = (
            minx - _BBOX_DATUM_ALLOWANCE_DEG,
            miny - _BBOX_DATUM_ALLOWANCE_DEG,
            maxx + _BBOX_DATUM_ALLOWANCE_DEG,
            maxy + _BBOX_DATUM_ALLOWANCE_DEG,
        )
        assert_within_bbox(raw_points, grown_bbox, "usmin")
    return features


def fetch_usmin(bbox_wgs84):
    """Fetch USMIN points intersecting `bbox_wgs84`. Performs I/O.

    The bbox is passed as longitude/latitude. The service interprets it in its
    own NAD27 frame; at this scale the datum difference is far smaller than a
    query box, so it affects which features fall near the edge and never their
    reported positions -- which are converted on parse.
    """
    params = {
        "service": "WFS",
        "version": "1.0.0",
        "request": "GetFeature",
        "typeName": USMIN_TYPENAME,
        "bbox": ",".join(str(v) for v in bbox_wgs84),
    }
    return parse_usmin(get_text(USMIN_URL, params, what="usmin"), bbox_wgs84=bbox_wgs84)
