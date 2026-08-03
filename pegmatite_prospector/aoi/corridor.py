"""Deriving a road corridor area of interest, in projected metres.

The area of interest is a buffer around a length of road rather than a bounding
box, and that choice buys one specific property: every candidate inside it is a
short walk from the vehicle *by construction*, rather than something sorted for
afterwards. A box of equal reach downloads far more tile and puts half its
candidates an hour's bushwhack away.

Distances are measured **along the road**, not straight-line to the anchor.
On a straight road the two agree; on a road that doubles back they do not, and
straight-line measurement would quietly admit ground that is a long walk from
anywhere you can park -- destroying the property the corridor exists to
guarantee.

Every coordinate here is EPSG:6342 metres. Doing this arithmetic in degrees
would need a latitude-dependent scale factor at every step and would be wrong
by a few per cent in the easting direction.
"""

import math


def along_road_distances(path, anchor):
    """Distance along `path` from the vertex nearest `anchor`, per vertex.

    `path` is an ordered sequence of `(x, y)` in metres. The result is parallel
    to `path`: element `i` is how far vertex `i` sits from the anchor vertex,
    measured by walking the polyline. Both directions are positive.
    """
    if not path:
        raise ValueError("cannot measure along an empty path")

    def straight(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])

    nearest = min(range(len(path)), key=lambda i: straight(path[i], anchor))
    distances = [0.0] * len(path)
    for i in range(nearest + 1, len(path)):
        distances[i] = distances[i - 1] + straight(path[i - 1], path[i])
    for i in range(nearest - 1, -1, -1):
        distances[i] = distances[i + 1] + straight(path[i + 1], path[i])
    return distances


def segment_within(path, anchor, half_length_m):
    """The vertices of `path` within `half_length_m` along-road of `anchor`.

    Road order is preserved rather than sorted by distance: callers treat the
    result as a polyline, and distance order would zig-zag outward from the
    middle.
    """
    distances = along_road_distances(path, anchor)
    return [point for point, d in zip(path, distances) if d <= half_length_m]


def buffered_bbox(points, buffer_m):
    """Axis-aligned bounding box of `points`, grown by `buffer_m` on each side.

    An axis-aligned box rather than a true polygon buffer: the box is used only
    to decide which 1 km tiles to fetch, and tiles are themselves axis-aligned,
    so a rounded buffer polygon would select the same tile set while adding a
    geometry dependency.
    """
    if buffer_m < 0:
        raise ValueError(f"buffer must be non-negative, got {buffer_m}")
    if not points:
        raise ValueError("cannot bound an empty point sequence")
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return (min(xs) - buffer_m, min(ys) - buffer_m, max(xs) + buffer_m, max(ys) + buffer_m)


def corridor_bbox(path, anchor, half_length_m, buffer_m):
    """The corridor bounding box: road within a length limit, then buffered."""
    return buffered_bbox(segment_within(path, anchor, half_length_m), buffer_m)
