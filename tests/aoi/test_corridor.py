import pytest

from pegmatite_prospector.aoi.corridor import (
    along_road_distances,
    buffered_bbox,
    corridor_bbox,
    segment_within,
)

# A straight 10 km road running due north through easting 486000, with a vertex
# every kilometre. Anchor sits exactly on the middle vertex.
STRAIGHT = [(486_000.0, 4_340_000.0 + 1000.0 * i) for i in range(11)]
ANCHOR = (486_000.0, 4_345_000.0)


def test_along_road_distance_is_zero_at_the_vertex_nearest_the_anchor():
    distances = along_road_distances(STRAIGHT, ANCHOR)
    assert distances[5] == pytest.approx(0.0)


def test_along_road_distance_grows_in_both_directions_from_the_anchor():
    # Measured along the road, not straight-line to the anchor. On a straight
    # road these coincide; the curved-road test below is what separates them.
    distances = along_road_distances(STRAIGHT, ANCHOR)
    assert distances[4] == pytest.approx(1000.0)
    assert distances[6] == pytest.approx(1000.0)
    assert distances[0] == pytest.approx(5000.0)
    assert distances[10] == pytest.approx(5000.0)


def test_along_road_distance_follows_the_road_rather_than_the_straight_line():
    # A road doubling back on itself: the far vertex is 3000 m of driving away
    # but only 1000 m as the crow flies. Buffering by straight-line distance
    # would silently include ground that is a long walk from the vehicle, which
    # is the entire property the corridor AOI exists to guarantee.
    hairpin = [
        (486_000.0, 4_345_000.0),
        (486_000.0, 4_346_000.0),
        (486_000.0 + 1000.0, 4_346_000.0),
        (486_000.0 + 1000.0, 4_345_000.0),
    ]
    distances = along_road_distances(hairpin, (486_000.0, 4_345_000.0))
    assert distances[3] == pytest.approx(3000.0)


def test_segment_within_keeps_only_vertices_inside_the_along_road_limit():
    segment = segment_within(STRAIGHT, ANCHOR, 2000.0)
    assert len(segment) == 5
    assert segment[0] == (486_000.0, 4_343_000.0)
    assert segment[-1] == (486_000.0, 4_347_000.0)


def test_segment_within_preserves_road_order_rather_than_sorting_by_distance():
    # Downstream code walks this as a polyline. Ordering it by distance from the
    # anchor would produce a path that zig-zags out from the middle.
    segment = segment_within(STRAIGHT, ANCHOR, 2000.0)
    assert segment == sorted(segment, key=lambda p: p[1])


def test_buffered_bbox_expands_by_the_buffer_on_every_side():
    box = buffered_bbox([(486_000.0, 4_345_000.0), (486_500.0, 4_346_000.0)], 400.0)
    assert box == (485_600.0, 4_344_600.0, 486_900.0, 4_346_400.0)


def test_corridor_bbox_composes_the_two_steps():
    box = corridor_bbox(STRAIGHT, ANCHOR, 2000.0, 400.0)
    assert box == (485_600.0, 4_342_600.0, 486_400.0, 4_347_400.0)


def test_a_zero_length_corridor_still_yields_a_box_around_the_nearest_vertex():
    # Degenerate but reachable via a bad config value, and an empty bbox
    # downstream would silently download nothing.
    box = corridor_bbox(STRAIGHT, ANCHOR, 0.0, 400.0)
    assert box == (485_600.0, 4_344_600.0, 486_400.0, 4_345_400.0)


def test_a_negative_buffer_is_rejected():
    with pytest.raises(ValueError, match="buffer"):
        buffered_bbox([(486_000.0, 4_345_000.0)], -10.0)


def test_an_empty_path_is_rejected_rather_than_yielding_a_nonsense_box():
    with pytest.raises(ValueError, match="empty"):
        along_road_distances([], ANCHOR)
