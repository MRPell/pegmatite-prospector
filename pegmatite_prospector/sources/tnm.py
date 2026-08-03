"""3DEP product discovery through The National Map Access API.

This adapter exists to resolve download URLs, and it carries the project's
sharpest observed trap. TNM returned **HTTP 200, no error field, no `total`
key, and an empty `items` list** for a bounding box that had returned 160 tiles
twenty minutes earlier, three attempts in a row. Parsed naively that response
says "there is no lidar here", which would shrink the area of interest without
a word and let the pipeline report clean coverage over ground it never looked
at.

The discriminator is the **presence of the `total` key**. A service that
answers zero is answering; one that omits the count has not answered. A genuine
empty-area response was never observed -- the guard is therefore deliberately
conservative, and an area legitimately outside 3DEP coverage will raise. That
is the safe direction to be wrong in, and `missing_cells` exists so the caller
can cross-check discovery against the tile grid rather than trusting either
alone.
"""

from dataclasses import dataclass

from pegmatite_prospector.aoi.tilegrid import cell_bounds, tile_cells
from pegmatite_prospector.sources.crs import LIDAR_CRS, WGS84, reproject
from pegmatite_prospector.sources.http import (
    MissingFieldError,
    SourceUnavailable,
    get_json,
)

TNM_URL = "https://tnmaccess.nationalmap.gov/api/v1/products"
TNM_SOURCE_CRS = WGS84

LPC_DATASET = "Lidar Point Cloud (LPC)"
DEM_1M_DATASET = "Digital Elevation Model (DEM) 1 meter"

# The single acquisition this project uses: QL1, 0.5 m DEM GSD, one sensor, one
# season, one spec, covering every named miarolitic intrusive center. That
# single-acquisition coverage is precisely what lets detection thresholds
# calibrated in one district transfer elsewhere without cross-project bias, so
# mixing acquisitions would forfeit the property the whole method rests on.
#
# Filtering is necessary because TNM's `datasets` parameter selects by product
# TYPE, not by project, so a corridor query returns every overlapping
# acquisition. Measured on the Topaz Point corridor: 18 D23 tiles (2.31 GB) plus
# 18 tiles of CO_Central_and_WesternCO_2016_A16 (1.20 GB) -- 36 tiles and 3.51 GB
# against the 18 actually wanted. The parent spec names that 2016 coverage as
# materially weaker and unused except as a change-detection reference, so
# presenting it in an approval bill would invite a human to authorise exactly the
# data the design rejects.
LIDAR_PROJECT = "CO_ArapahoRooseveltPikeNF_D23"


@dataclass(frozen=True)
class Product:
    """One downloadable 3DEP product, extent in `TNM_SOURCE_CRS`."""

    title: str
    download_url: str
    size_bytes: int
    bbox_wgs84: tuple[float, float, float, float]


def _assert_geographic(bbox, title):
    """Reject a product extent that is not plausibly in degrees.

    Unlike the road service, TNM publishes **no CRS field to assert against**:
    items carry a `boundingBox` and an `extent` whose value is the literal
    string `"Varies"`, and the response has no `spatialReference` anywhere. So
    the authority-code check that `roads.py` performs is simply unavailable
    here, and the declared frame rests on API documentation rather than on
    anything the payload states.

    What can still be checked is the magnitude. A switch to projected
    coordinates would put easting in the hundreds of thousands, far outside the
    geographic range, so this catches the coarse version of the failure even
    though it cannot catch a swap between two different geographic datums. A
    weaker guarantee than an authority code, and the strongest this API affords
    -- recorded so the difference is not mistaken for an oversight.
    """
    minx, miny, maxx, maxy = bbox
    if not all(-180.0 <= v <= 180.0 for v in (minx, maxx)):
        raise SourceUnavailable(
            f"TNM item {title!r} reports longitude outside [-180, 180]: {bbox}. The extent "
            "is not in the geographic frame this adapter assumes."
        )
    if not all(-90.0 <= v <= 90.0 for v in (miny, maxy)):
        raise SourceUnavailable(
            f"TNM item {title!r} reports latitude outside [-90, 90]: {bbox}. The extent "
            "is not in the geographic frame this adapter assumes."
        )


def parse_products(payload):
    """Convert a TNM products response into `Product`s.

    Raises `SourceUnavailable` when the response cannot be distinguished from a
    service failure -- see the module docstring -- and `MissingFieldError` when
    it answered but omitted a field an item cannot be built without.
    """
    if "total" not in payload:
        raise SourceUnavailable(
            "TNM returned a response with no 'total' key: ambiguous between "
            "'no products here' and a failed request. Refusing to report zero "
            "products, because that silently shrinks the area of interest."
        )
    items = payload.get("items")
    if items is None:
        raise MissingFieldError("TNM response has 'total' but no 'items' key")

    products = []
    for item in items:
        extent = item.get("boundingBox") or {}
        try:
            bbox = (
                float(extent["minX"]),
                float(extent["minY"]),
                float(extent["maxX"]),
                float(extent["maxY"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise MissingFieldError(
                f"TNM item {item.get('title')!r} has no usable boundingBox; tile identity "
                "comes from this field, so it cannot be defaulted"
            ) from exc
        title = str(item.get("title") or "")
        _assert_geographic(bbox, title)
        try:
            size_bytes = int(item["sizeInBytes"])
        except (KeyError, TypeError, ValueError) as exc:
            # No zero default here specifically. The size is the whole content of
            # the human approval gate that stands between this project and an
            # accidental terabyte, so a missing size understates the bill and
            # invites approval of a download nobody has seen the cost of.
            raise MissingFieldError(
                f"TNM item {title!r} has no usable sizeInBytes; the download bill is what "
                "the approval gate exists to show, so it cannot be defaulted to zero"
            ) from exc
        products.append(
            Product(
                title=title,
                download_url=str(item.get("downloadURL") or ""),
                size_bytes=size_bytes,
                bbox_wgs84=bbox,
            )
        )
    return products


def products_for_project(products, project):
    """Keep only the products belonging to one 3DEP acquisition.

    Matched on the product title, which carries the project name -- e.g.
    `USGS Lidar Point Cloud CO_ArapahoRooseveltPikeNF_D23 48904342`. A substring
    test rather than a parse: the title format is not contractual, and a parse
    that silently mismatched would drop every tile and report an empty corridor,
    which is the failure mode this project is least willing to accept.
    """
    if not project:
        raise ValueError("project must be a non-empty string; an empty filter keeps everything")
    return [p for p in products if project in p.title]


def fetch_products(dataset, bbox_wgs84, *, project=None, max_items=500):
    """Fetch products of `dataset` intersecting `bbox_wgs84`. Performs I/O.

    Passing `project` restricts the result to one acquisition -- see
    `LIDAR_PROJECT` for why that matters. Omitting it returns every overlapping
    acquisition, which is what the raw service does.
    """
    params = {
        "datasets": dataset,
        "bbox": ",".join(f"{v:.6f}" for v in bbox_wgs84),
        "max": str(max_items),
        "outputFormat": "JSON",
    }
    products = parse_products(get_json(TNM_URL, params, what=f"TNM {dataset}"))
    return products if project is None else products_for_project(products, project)


def missing_cells(products, bbox_utm):
    """Grid cells inside `bbox_utm` that no product's extent covers.

    The cross-check that makes the empty-response guard useful: the tile grid
    says how many 1 km cells an area of interest spans, independent of any API,
    so a discovery response short of that expectation names the shortfall
    instead of absorbing it.

    Coverage is tested at each cell's centre. A cell is 1 km across and the
    products are tiles on the same grid, so centre containment and true overlap
    agree except on exact seams, and a seam disagreement would report a cell as
    missing -- again the safe direction.
    """
    gaps = []
    for cell in tile_cells(bbox_utm):
        minx, miny, maxx, maxy = cell_bounds(cell)
        lons, lats = reproject(
            [(minx + maxx) / 2.0], [(miny + maxy) / 2.0], LIDAR_CRS, TNM_SOURCE_CRS
        )
        lon, lat = lons[0], lats[0]
        if not any(
            p.bbox_wgs84[0] <= lon <= p.bbox_wgs84[2] and p.bbox_wgs84[1] <= lat <= p.bbox_wgs84[3]
            for p in products
        ):
            gaps.append(cell)
    return gaps
