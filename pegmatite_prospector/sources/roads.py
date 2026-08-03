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

from pegmatite_prospector.sources.crs import LIDAR_CRS, WGS84, reproject
from pegmatite_prospector.sources.http import assert_within_bbox, get_json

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


def parse_roads(payload, *, bbox_wgs84=None):
    """Convert an ArcGIS query response into `RoadSegment`s in `LIDAR_CRS`.

    Raises `MissingFieldError` on an ArcGIS error payload, or on any feature
    whose `name` is absent or null. Passing `bbox_wgs84` additionally verifies
    the service honoured the spatial filter.
    """
    if "error" in payload:
        raise MissingFieldError(f"road service error: {payload['error'].get('message')}")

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
        assert_within_bbox(all_points, bbox_wgs84, "usfs roads")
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
