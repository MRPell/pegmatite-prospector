"""Run the detector at mapped mine features on the delivered 1 m DEM.

Run:

    .venv/bin/python -m scripts.sanity_check_mapped_features

The cheapest possible check on the detector, and the gate on whether the
expensive work is worth starting. It streams small windows of the delivered 1 m
DEM over `/vsicurl` at each USMIN feature near Devil's Head and runs the
existing detector unchanged. No download, no PDAL, no ground reclassification.

**Read the asymmetry before reading the output.** If the detector reports
nothing at a mapped hundred-metre open-pit mine, something is broken, and that
is worth knowing before a day of toolchain work. A hit establishes almost
nothing: the mapped features are the wrong size class for a detector tuned to
1-3 m hand-dug pits, the delivered DEM carries the ground classification this
project explicitly rejected, and USMIN positions are digitised from 1:24,000
sheets at plus-or-minus 12-40 m. This check can demonstrate the detector is
broken. It cannot demonstrate it is good.
"""

import argparse
import math
import sys

from pegmatite_prospector.detect.candidates import find_candidates
from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.sources.crs import DELIVERED_DEM_CRS, LIDAR_CRS, WGS84, reproject
from pegmatite_prospector.sources.dem import window_around
from pegmatite_prospector.sources.tnm import DEM_1M_DATASET, LIDAR_PROJECT, fetch_products
from pegmatite_prospector.sources.usmin import fetch_usmin

# The Dakan Mountain and Devils Head quads, where the nearest mapped features to
# Topaz Point sit -- 5.4 to 7.3 km away. Wide enough to include them all.
SEARCH_BBOX_WGS84 = (-105.10, 39.17, -105.02, 39.30)
# Half-width of the DEM window per feature. Comfortably larger than the biggest
# mapped feature here, and still kilobytes over /vsicurl.
WINDOW_HALF_WIDTH_M = 150.0


def nearest_candidate_distance(candidates, easting, northing):
    """Distance in metres to the closest candidate, or None if there are none."""
    distances = [math.hypot(c.easting - easting, c.northing - northing) for c in candidates]
    return min(distances) if distances else None


def format_sanity_report(rows):
    """Render the per-feature results, caveat included."""
    if not rows:
        return (
            "\nNo features were testable: the query returned no USMIN features, or no "
            "DEM tile covered any of them.\n"
        )

    silent = sum(1 for r in rows if r["n_candidates"] == 0)
    lines = [
        "",
        "=" * 78,
        "  Desk sanity check: detector against mapped features, delivered 1 m DEM",
        "=" * 78,
        "",
        "  This check can demonstrate the detector is broken. It cannot",
        "  demonstrate it is good. The mapped features are open pit mines and",
        "  quarries -- tens to hundreds of metres across -- against a detector",
        "  tuned for 1-3 m hand-dug pits; the delivered DEM uses the ground",
        "  classification this project rejected; and USMIN positions carry",
        "  plus-or-minus 12-40 m from 1:24,000 digitising. Treat a hit as",
        "  'nothing is obviously broken', never as validation.",
        "",
        "  A MISS proves as little as a hit, for the same reason. max_diameter_m",
        "  is 30 m, so a 100 m open pit is rejected BY DESIGN: zero candidates at",
        "  such a feature is correct behaviour, not a defect. The signal is the",
        "  aggregate, not the row -- most features hitting means nothing is",
        "  obviously broken; ALL of them silent would mean something is; a few",
        "  scattered NO DETECTION rows mean neither. Check `nearest` against the",
        "  plus-or-minus 12-40 m above before treating any single hit as related",
        "  to its feature at all.",
        "",
        f"  {silent} of {len(rows)} features produced no candidates at all.",
        "",
        f"  {'type':22s} {'quad':16s} {'cands':>6s} {'nearest':>9s}",
        f"  {'-' * 22} {'-' * 16} {'-' * 6} {'-' * 9}",
    ]
    for row in rows:
        nearest = "-" if row["nearest_m"] is None else f"{row['nearest_m']:.1f} m"
        flag = "   <-- NO DETECTION" if row["n_candidates"] == 0 else ""
        lines.append(
            f"  {row['feature_type'][:22]:22s} {row['quad_name'][:16]:16s} "
            f"{row['n_candidates']:>6d} {nearest:>9s}{flag}"
        )
        if row["note"]:
            lines.append(f"      note: {row['note']}")
    lines += ["", "=" * 78, ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--half-width", type=float, default=WINDOW_HALF_WIDTH_M)
    args = parser.parse_args(argv)

    print("Fetching USMIN features...", file=sys.stderr)
    features = fetch_usmin(SEARCH_BBOX_WGS84)
    print(f"  {len(features)} features", file=sys.stderr)

    # Filtered to the one acquisition, for the same reason the corridor gate is:
    # this query returns four overlapping acquisitions (measured: 3 D23, 3 from
    # 2016, 1 from CO_EasternColorado_2018_A18, 1 from CO_DRCOG_2020_B20), and the
    # parent spec names every predecessor as materially weaker and unused except
    # as a change-detection reference. Without the filter, `covering[0]` below
    # could hand the detector a 2016 raster and the whole check would be measuring
    # the wrong data while looking like it worked.
    print(f"Discovering 1 m DEM tiles for {LIDAR_PROJECT}...", file=sys.stderr)
    products = fetch_products(DEM_1M_DATASET, SEARCH_BBOX_WGS84, project=LIDAR_PROJECT)
    print(f"  {len(products)} DEM tiles", file=sys.stderr)

    config = DetectConfig()
    rows = []
    for feature in features:
        lons, lats = reproject([feature.easting], [feature.northing], LIDAR_CRS, WGS84)
        lon, lat = lons[0], lats[0]
        covering = [
            p
            for p in products
            if p.bbox_wgs84[0] <= lon <= p.bbox_wgs84[2]
            and p.bbox_wgs84[1] <= lat <= p.bbox_wgs84[3]
        ]
        if not covering:
            rows.append(
                {
                    "feature_type": feature.feature_type,
                    "quad_name": feature.quad_name,
                    "easting": feature.easting,
                    "northing": feature.northing,
                    "n_candidates": 0,
                    "nearest_m": None,
                    "note": "no DEM tile covers this feature",
                }
            )
            continue

        note = ""
        try:
            # DELIVERED_DEM_CRS, not LIDAR_CRS: the delivered 1 m DEM declares
            # EPSG:26913 while the point-cloud metadata declares EPSG:6342. The
            # two realizations are numerically identical under the installed
            # pyproj, so nothing shifts -- but the assertion must name what the
            # service actually sends or it stops being a guard.
            window = window_around(
                covering[0].download_url,
                feature.easting,
                feature.northing,
                args.half_width,
                expected_crs=DELIVERED_DEM_CRS,
            )
            # ground_return_counts is None: there is no point cloud here, so
            # every candidate's coverage_confidence comes back None. That is
            # correct rather than missing -- confidence needs returns to count.
            candidates = find_candidates(window.values, window.cellsize, window.transform, config)
        except Exception as exc:  # noqa: BLE001
            # A per-feature failure must not end the run: 11 identical notes made the
            # CRS bug's systematic nature obvious, where crashing on the first
            # feature would have looked like one bad tile.
            candidates = []
            note = f"{type(exc).__name__}: {exc}"

        rows.append(
            {
                "feature_type": feature.feature_type,
                "quad_name": feature.quad_name,
                "easting": feature.easting,
                "northing": feature.northing,
                "n_candidates": len(candidates),
                "nearest_m": nearest_candidate_distance(
                    candidates, feature.easting, feature.northing
                ),
                "note": note,
            }
        )

    print(format_sanity_report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
