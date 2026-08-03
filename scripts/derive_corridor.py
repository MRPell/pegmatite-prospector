"""Derive the Topaz Point corridor and report the download bill. Downloads nothing.

Run:

    .venv/bin/python -m scripts.derive_corridor --half-length 3000 --buffer 400

Per ADR 0001 this script is a **gate**, not a fetcher. It resolves the corridor,
lists the tiles that cover it, prints the byte count, and stops. Downloading is
a separate deliberate act by a human who has read the number, because the
batholith bounding box holds 9,188 tiles and roughly 1.1 TB, and an accidental
bulk fetch is a real failure mode rather than a hypothetical one.
"""

import argparse
import sys

from pegmatite_prospector.aoi.corridor import along_road_distances, corridor_bbox
from pegmatite_prospector.aoi.tilegrid import tile_cells
from pegmatite_prospector.sources.crs import LIDAR_CRS, WGS84, reproject
from pegmatite_prospector.sources.roads import fetch_roads
from pegmatite_prospector.sources.tnm import (
    LIDAR_PROJECT,
    LPC_DATASET,
    fetch_products,
    missing_cells,
)

# Topaz Point Picnic Area, a.k.a. Virgins Bath Picnic Ground: 8,809 ft, on the
# Devils Head 7.5' quad. The one human-supplied input in the whole derivation,
# so it lives here where a reviewer can see it rather than in a config file.
TOPAZ_POINT_WGS84 = (-105.1191561, 39.2577683)

ROAD_NAME = "RAMPART RANGE"
# Generous enough to capture the whole named route near the anchor before the
# along-road limit trims it. FSR 300 runs 11.7 km north and 17.8 km south.
ROAD_SEARCH_PAD_DEG = 0.25

# Road vertices are metres apart, so a path that genuinely spans the requested
# half-length overshoots it by far more than this. The tolerance exists only so
# floating-point noise cannot raise a warning that means nothing.
REACH_TOLERANCE_M = 1.0


def format_reach_warning(path, anchor, half_length_m, n_paths):
    """Warn when `path` does not reach `half_length_m` both ways from `anchor`.

    Returns `None` when the reach is adequate.

    Only one path is measured, because only the longest is used. If USFS ever
    returns FSR 300 as two features or two paths -- a routine consequence of a
    district-boundary split or a data refresh -- the corridor is derived from the
    longer fragment alone: a smaller bbox and fewer tiles, with the printed
    dimensions the only thing that would ever say so. This makes it say so.
    """
    distances = along_road_distances(path, anchor)
    toward_start = half_length_m - distances[0]
    toward_end = half_length_m - distances[-1]
    if max(toward_start, toward_end) <= REACH_TOLERANCE_M:
        return None
    reach = f"{distances[0]:.0f} m toward its start and {distances[-1]:.0f} m toward its end"
    short = f"{max(0.0, toward_start):.0f} m and {max(0.0, toward_end):.0f} m"
    return "\n".join(
        [
            "",
            f"WARNING: the road path used reaches {reach} from the anchor,",
            f"  against the {half_length_m:.0f} m requested each way -- short by {short}",
            "  respectively. The corridor and the tile bill below are correspondingly",
            f"  smaller than the sizing table predicts. {n_paths} path(s) were returned and",
            "  the longest was used, so a split route contributes only one limb. A",
            "  genuinely short road near the end of a route produces this legitimately.",
            "",
        ]
    )


def format_download_bill(products, missing):
    """Render the tile list, total size, and any grid shortfall, as text."""
    total_bytes = sum(p.size_bytes for p in products)
    lines = [
        "",
        "=" * 72,
        f"  {len(products)} tiles, {total_bytes / 1e9:.2f} GB",
        "=" * 72,
    ]
    if missing:
        lines += [
            "",
            f"  WARNING: {len(missing)} grid cells in the corridor are covered by no",
            "  product returned by discovery. The 1 km tile grid expects coverage",
            "  there. Either the area is genuinely outside 3DEP, or the discovery",
            "  service under-reported -- it has returned empty HTTP 200 responses",
            "  before. Resolve this before treating the tile list as complete.",
            "",
            "  Uncovered cells (easting_km, northing_km):",
        ]
        lines += [f"    {cell}" for cell in missing[:20]]
        if len(missing) > 20:
            lines.append(f"    ... and {len(missing) - 20} more")
    else:
        lines.append("  Every grid cell in the corridor is covered by a discovered product.")

    lines += ["", "  Tiles:"]
    for product in sorted(products, key=lambda p: p.title):
        lines.append(f"    {product.size_bytes / 1e6:7.1f} MB  {product.title}")

    lines += [
        "",
        "  Nothing was fetched: no data has been downloaded. Review the figures",
        "  above, then download deliberately if they are acceptable.",
        "=" * 72,
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--half-length",
        type=float,
        default=3000.0,
        help="metres of road each way from the anchor (default 3000)",
    )
    parser.add_argument(
        "--buffer", type=float, default=400.0, help="metres each side of the road (default 400)"
    )
    args = parser.parse_args(argv)

    lon, lat = TOPAZ_POINT_WGS84
    pad = ROAD_SEARCH_PAD_DEG
    search_box = (lon - pad, lat - pad, lon + pad, lat + pad)

    print(f"Fetching {ROAD_NAME} centreline...", file=sys.stderr)
    segments = fetch_roads(search_box, name=ROAD_NAME)
    if not segments:
        print(f"ERROR: no road named {ROAD_NAME} found near the anchor.", file=sys.stderr)
        return 1
    paths = [p for s in segments for p in s.paths]
    path = max(paths, key=len)
    print(f"  {len(path)} vertices, longest of {len(paths)} path(s)", file=sys.stderr)

    anchor_xs, anchor_ys = reproject([lon], [lat], WGS84, LIDAR_CRS)
    anchor = (anchor_xs[0], anchor_ys[0])
    warning = format_reach_warning(path, anchor, args.half_length, len(paths))
    if warning:
        print(warning, file=sys.stderr)
    bbox_utm = corridor_bbox(path, anchor, args.half_length, args.buffer)
    width_km = (bbox_utm[2] - bbox_utm[0]) / 1000.0
    height_km = (bbox_utm[3] - bbox_utm[1]) / 1000.0
    cells = tile_cells(bbox_utm)
    print(
        f"  corridor {width_km:.1f} x {height_km:.1f} km "
        f"= {width_km * height_km:.1f} km2, {len(cells)} grid cells",
        file=sys.stderr,
    )

    xs, ys = reproject([bbox_utm[0], bbox_utm[2]], [bbox_utm[1], bbox_utm[3]], LIDAR_CRS, WGS84)
    bbox_wgs84 = (xs[0], ys[0], xs[1], ys[1])

    print(f"Discovering lidar tiles for {LIDAR_PROJECT}...", file=sys.stderr)
    products = fetch_products(LPC_DATASET, bbox_wgs84, project=LIDAR_PROJECT)
    print(format_download_bill(products, missing_cells(products, bbox_utm)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
