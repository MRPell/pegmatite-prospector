"""National Forest System Roads, from the USFS Enterprise Data Warehouse.

The corridor this project surveys is defined by a road, so the road geometry is
load-bearing: an error here moves the entire area of interest.

One trap, hit while designing this: **the service's field names are lowercase.**
Querying `outFields=NAME` returns features with every attribute present and
every value null -- a response that parses cleanly and is entirely useless.
`parse_roads` therefore refuses a feature whose name is null or absent instead
of carrying it forward.
"""

from dataclasses import dataclass

from pegmatite_prospector.sources.crs import LIDAR_CRS, WGS84, assert_crs, reproject
from pegmatite_prospector.sources.http import SuspiciousResponse, get_json

ROAD_SERVICE_URL = (
    "https://apps.fs.usda.gov/arcx/rest/services/EDW/EDW_RoadBasic_01/MapServer/0/query"
)
# The service is queried with outSR=4326 and returns geographic coordinates.
ROAD_SOURCE_CRS = WGS84

# Lowercase, because that is what the service publishes. Requesting the
# uppercase aliases silently yields nulls.
_FIELDS = "name,id,surface_type,oper_maint_level,loc_error,gis_miles,route_status"


class MissingFieldError(ValueError):
    """A response arrived but lacked a field the adapter depends on."""


def _assert_response_crs(payload):
    """Verify the service honoured the requested output CRS.

    The query sends `outSR=4326`, but a request parameter is a request, not a
    guarantee, and the response carries its own `spatialReference` -- so the
    check is available for free. Skipping it is exactly the silent-CRS-mismatch
    failure this project names as its top risk: coordinates arriving in an
    unexpected frame get reprojected as though they were WGS84 and come out as
    plausible-looking, confidently wrong metres that nothing downstream can
    detect.

    A response with no `spatialReference` raises rather than defaulting. The
    field is present in every observed response, so its absence means the
    service changed shape, and assuming a frame at that point is the one thing
    this function exists to prevent.
    """
    spatial_reference = payload.get("spatialReference")
    if not spatial_reference:
        raise MissingFieldError(
            "road service response has no 'spatialReference'; the output CRS cannot be "
            "verified, and assuming one risks reprojecting from the wrong frame"
        )
    # ArcGIS reports both; `latestWkid` is the current authority code where they
    # differ (e.g. 102100 against 3857 for Web Mercator).
    wkid = spatial_reference.get("latestWkid") or spatial_reference.get("wkid")
    if wkid is None:
        raise MissingFieldError(
            f"road service 'spatialReference' carries neither wkid nor latestWkid: "
            f"{spatial_reference}"
        )
    assert_crs(f"EPSG:{wkid}", ROAD_SOURCE_CRS, "usfs roads")


@dataclass(frozen=True)
class RoadSegment:
    """One road feature, geometry already in `LIDAR_CRS` metres."""

    name: str
    road_id: str
    # Tuples rather than lists so the dataclass stays hashable. A frozen
    # dataclass holding a list compares correctly and raises only at the first
    # call site that needs a set or a dict key.
    paths: tuple[tuple[tuple[float, float], ...], ...]
    gis_miles: float
    loc_error: str


# The query uses `esriSpatialRelIntersects`, so a road crossing the boundary is
# returned *in full* and its far vertices legitimately fall outside the requested
# box. Containment is therefore the wrong assertion: it fires on correct data.
# Measured on a real 0.5 deg query -- 245 features, 24,980 vertices, 967 of them
# (3.9%) outside the box, across 10 boundary-straddling features.
#
# What still needs catching is a service that ignored the filter and returned
# everything, as MRDS was observed doing. Its signature is an extent spanning the
# continent, not one overhanging a boundary by a single road's length. One degree
# is ~85 km of longitude here -- larger than any single Forest Service road
# feature, and roughly 58x smaller than the span of a national response. Largest
# overhang actually observed: 0.021 deg.
_MAX_OVERHANG_DEG = 1.0


def _assert_bbox_was_applied(points, bbox, what):
    """Raise unless the returned extent is consistent with the requested bbox.

    Deliberately weaker than containment, because an intersects query cannot
    promise containment. This asks only whether the filter was applied at all.
    """
    if not points:
        return
    minx, miny, maxx, maxy = bbox
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    overhangs = {
        "west": minx - min(xs),
        "east": max(xs) - maxx,
        "south": miny - min(ys),
        "north": max(ys) - maxy,
    }
    worst_side = max(overhangs, key=overhangs.__getitem__)
    worst = overhangs[worst_side]
    if worst > _MAX_OVERHANG_DEG:
        raise SuspiciousResponse(
            f"{what}: returned geometry extends {worst:.2f} deg beyond the requested bbox "
            f"on the {worst_side} side, over the {_MAX_OVERHANG_DEG} deg allowance; the "
            "spatial filter appears not to have been applied"
        )


def parse_roads(payload, *, bbox_wgs84=None):
    """Convert an ArcGIS query response into `RoadSegment`s in `LIDAR_CRS`.

    Raises `MissingFieldError` on an ArcGIS error payload, or on any feature
    whose `name` is absent or null. Passing `bbox_wgs84` additionally verifies
    the service honoured the spatial filter.
    """
    if "error" in payload:
        raise MissingFieldError(f"road service error: {payload['error'].get('message')}")

    _assert_response_crs(payload)

    features = payload.get("features")
    if features is None:
        raise MissingFieldError("road service response has no 'features' key")

    all_points = []
    segments = []
    for feature in features:
        attributes = feature.get("attributes") or {}
        if "name" not in attributes:
            raise MissingFieldError(
                "road feature has no 'name' attribute; the service fields are lowercase "
                "and requesting 'NAME' returns nulls"
            )
        name = attributes["name"]
        if not name:
            raise MissingFieldError(
                f"road feature {attributes.get('id')!r} has a null 'name'; refusing to "
                "derive a corridor from an unidentified road"
            )

        paths = []
        for path in feature.get("geometry", {}).get("paths", []):
            lons = [vertex[0] for vertex in path]
            lats = [vertex[1] for vertex in path]
            all_points.extend(zip(lons, lats))
            xs, ys = reproject(lons, lats, ROAD_SOURCE_CRS, LIDAR_CRS)
            paths.append(tuple(zip(xs, ys)))

        segments.append(
            RoadSegment(
                name=name,
                road_id=str(attributes.get("id") or ""),
                paths=tuple(paths),
                gis_miles=float(attributes.get("gis_miles") or 0.0),
                loc_error=str(attributes.get("loc_error") or ""),
            )
        )

    if bbox_wgs84 is not None:
        _assert_bbox_was_applied(all_points, bbox_wgs84, "usfs roads")
    return segments


def fetch_roads(bbox_wgs84, *, name=None):
    """Fetch road segments intersecting `bbox_wgs84`, optionally filtered by name.

    `bbox_wgs84` is `(minlon, minlat, maxlon, maxlat)`. Returned geometry is in
    `LIDAR_CRS`. Performs I/O; not unit-tested.
    """
    params = {
        "geometry": ",".join(str(v) for v in bbox_wgs84),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": _FIELDS,
        "returnGeometry": "true",
        "f": "json",
    }
    payload = get_json(ROAD_SERVICE_URL, params, what="usfs roads")
    segments = parse_roads(payload, bbox_wgs84=bbox_wgs84)
    if name is not None:
        segments = [s for s in segments if s.name.upper() == name.upper()]
    return segments
