"""The 3DEP lidar tile grid, as geometry rather than as filenames.

USGS delivers the point cloud on a 1 km grid aligned to UTM zone 13N, verified
against tile 48604345 (easting 486 km, northing 4345 km). Knowing the grid
arithmetically matters for one specific reason: it gives an *expected* tile
count for an area of interest, independent of any API. A discovery service that
returns fewer tiles than the grid predicts is a service that failed, and
without an independent expectation that failure looks exactly like a smaller
area of interest.

Deliberately absent: any function producing a tile *name*. The delivered
filename encoding was not verified -- 486 km and 4345 km concatenate to seven
digits against an observed eight -- and a synthesised URL built on a guessed
scheme would fail confidently rather than loudly. Tile identity comes from the
discovery service's own reported extent instead.
"""

import math

TILE_SIZE_M = 1000.0


def tile_cells(bbox_utm):
    """Return the grid cells intersecting `bbox_utm`, sorted.

    `bbox_utm` is `(minx, miny, maxx, maxy)` in EPSG:6342 metres. Cells are
    `(easting_km, northing_km)` integer pairs naming the cell's lower-left
    corner.

    Cell extents are treated as half-open, `[start, start + 1000)`, so a bbox
    whose maximum lands exactly on a cell edge does not pick up the cell beyond
    it. The alternative inflates every download estimate by a full perimeter of
    tiles, which on this project is the difference between a gate a human
    approves and one they learn to wave through.
    """
    minx, miny, maxx, maxy = bbox_utm
    if maxx < minx or maxy < miny:
        raise ValueError(f"bbox is inverted: {bbox_utm}")
    x0 = math.floor(minx / TILE_SIZE_M)
    y0 = math.floor(miny / TILE_SIZE_M)
    # `ceil` on the upper edge, so an exact multiple does not add a row. A bbox
    # of zero extent still yields the single cell containing it.
    x1 = max(x0 + 1, math.ceil(maxx / TILE_SIZE_M))
    y1 = max(y0 + 1, math.ceil(maxy / TILE_SIZE_M))
    return [(x, y) for x in range(x0, x1) for y in range(y0, y1)]


def cell_bounds(cell):
    """Return `(minx, miny, maxx, maxy)` in EPSG:6342 metres for one cell."""
    easting_km, northing_km = cell
    minx = easting_km * TILE_SIZE_M
    miny = northing_km * TILE_SIZE_M
    return (minx, miny, minx + TILE_SIZE_M, miny + TILE_SIZE_M)
