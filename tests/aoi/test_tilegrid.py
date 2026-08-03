from pegmatite_prospector.aoi.tilegrid import TILE_SIZE_M, cell_bounds, tile_cells


def test_tiles_are_one_kilometre():
    # Verified against 3DEP LPC tile 48604345, whose geographic extent spans
    # 0.0116 deg of longitude at 39.26 N -- almost exactly 1000 m.
    assert TILE_SIZE_M == 1000.0


def test_a_bbox_inside_a_single_cell_returns_that_one_cell():
    cells = tile_cells((486_200.0, 4_345_300.0, 486_800.0, 4_345_700.0))
    assert cells == [(486, 4345)]


def test_a_bbox_straddling_a_cell_boundary_returns_both_cells():
    # 487000 is a cell edge. A bbox crossing it needs both neighbours, because
    # a pit sitting on the seam is otherwise silently outside the download.
    cells = tile_cells((486_800.0, 4_345_300.0, 487_200.0, 4_345_700.0))
    assert cells == [(486, 4345), (487, 4345)]


def test_cells_are_returned_in_a_stable_sorted_order():
    # The download gate prints this list for a human to approve, and a list that
    # reorders between runs cannot be diffed against the previous approval.
    cells = tile_cells((486_500.0, 4_345_500.0, 488_500.0, 4_347_500.0))
    assert cells == sorted(cells)
    assert cells[0] == (486, 4345)
    assert len(cells) == 9


def test_a_bbox_exactly_on_cell_edges_does_not_pick_up_a_phantom_extra_row():
    # Half-open intervals: a bbox from 486000 to 488000 spans cells 486 and 487,
    # not 488. Getting this wrong inflates every download estimate by a whole
    # perimeter of tiles.
    cells = tile_cells((486_000.0, 4_345_000.0, 488_000.0, 4_347_000.0))
    assert cells == [(486, 4345), (486, 4346), (487, 4345), (487, 4346)]


def test_cell_bounds_round_trips_a_cell_back_to_metres():
    assert cell_bounds((486, 4345)) == (486_000.0, 4_345_000.0, 487_000.0, 4_346_000.0)


def test_every_returned_cell_actually_intersects_the_requested_bbox():
    bbox = (486_400.0, 4_345_400.0, 489_600.0, 4_348_600.0)
    for cell in tile_cells(bbox):
        minx, miny, maxx, maxy = cell_bounds(cell)
        assert minx < bbox[2] and maxx > bbox[0]
        assert miny < bbox[3] and maxy > bbox[1]
