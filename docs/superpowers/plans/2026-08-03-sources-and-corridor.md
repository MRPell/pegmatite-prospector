# `sources/` + corridor derivation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the network boundary layer and the AOI derivation, ending with a desk-only sanity check that can prove the existing detector broken before any point-cloud work is paid for.

**Architecture:** Two new packages. `sources/` performs all I/O and is the only layer that knows HTTP exists; each adapter splits into a **pure parse function** (tested against committed recorded responses) and a **thin fetch function** (does I/O, not unit-tested). `aoi/` is pure geometry in projected metres — along-road segmentation, buffering, and the 1 km tile grid — with no I/O at all. Two manually-run scripts sit on top: one derives the corridor and reports the download bill for human approval, one runs the existing detector against mapped features on a streamed DEM.

**Tech Stack:** Python 3.12, requests, rasterio (bundles its own GDAL), pyproj, numpy, pytest, ruff.

This plan implements **Plan 1 only** of the three-plan decomposition in
[2026-08-03-topaz-point-field-verification-design.md](../specs/2026-08-03-topaz-point-field-verification-design.md).
Plan 2 (DTM/SMRF) and Plan 3 (detection, land status, register, field kit) are deliberately not
planned yet — the spec gates them on this plan's result.

## Global Constraints

- Python **3.12** exactly. The system default is 3.14.4, which predates reliable prebuilt
  `rasterio`/`GDAL`/`PDAL` wheels. `requires-python = "==3.12.*"` stays as it is.
- **`sources/` is the only layer that performs I/O.** Nothing above it knows HTTP exists.
- **`aoi/` performs no I/O.** Pure functions, coordinates in, coordinates out.
- **Every adapter asserts its source CRS at the boundary and reprojects explicitly.** Silent CRS
  mismatch is the project's named top risk. No implicit handling anywhere.
- **No mocking of internal code.** Parse functions are pure and tested against committed recorded
  response fixtures. Fetch functions do I/O and are not unit-tested; they are exercised by the
  manually-run scripts.
- **No geospatial data files committed.** `data/` is gitignored, as are `*.laz`, `*.las`, `*.tif`,
  `*.gpkg`. Recorded JSON/XML API responses are not geospatial data files and *are* committed, but
  must be trimmed to a handful of features.
- **No download without human approval.** Per ADR 0001, any code path that would fetch bulk data
  reports the byte count and stops.
- All projected work is **EPSG:6342** (NAD83(2011) / UTM 13N). Elevation is metres.
- `line-length = 100` (ruff, already configured).
- Do **not** modify `pegmatite_prospector/detect/` or `pegmatite_prospector/terrain/` in this plan.
  The detector is used as-is; if it needs changing, that is a finding to report, not a task.

## File Structure

**New package `pegmatite_prospector/sources/`** — the network boundary.

| File | Responsibility |
| --- | --- |
| `__init__.py` | Empty, matching `terrain/` and `detect/`. |
| `crs.py` | CRS constants and the two explicit primitives: assert a declared CRS, reproject coordinates. |
| `http.py` | One retrying GET. Raises rather than returning something it cannot vouch for. |
| `tnm.py` | 3DEP product discovery. Parse + fetch. Owns the empty-200 guard. |
| `roads.py` | USFS National Forest System Roads. Parse + fetch. Owns the lowercase-field assertion. |
| `usmin.py` | USMIN WFS prospect/mine points. Parse + fetch. Owns the NAD27 conversion. |
| `dem.py` | Windowed reads from the delivered 1 m DEM over `/vsicurl`. |

**New package `pegmatite_prospector/aoi/`** — pure AOI geometry.

| File | Responsibility |
| --- | --- |
| `__init__.py` | Empty. |
| `corridor.py` | Along-road distance, segment extraction, buffered bounding box. |
| `tilegrid.py` | The 1 km grid: which tile cells a bbox touches, and their bounds. |

**New `scripts/`** — manually run, not CI, not imported by the package.

| File | Responsibility |
| --- | --- |
| `__init__.py` | Empty. Present only so the pure helpers in these scripts are importable by tests. |
| `derive_corridor.py` | Anchor → FSR 300 → buffer → tile grid → **print the bill and stop**. |
| `sanity_check_mapped_features.py` | Stream 1 m DEM windows at USMIN features, run the detector, report. |

`scripts/` is deliberately excluded from `[tool.setuptools.packages.find].include`, so it is never
installed with the package. Its pure helpers are tested from `tests/scripts/`.

**Tests** mirror the package layout: `tests/sources/`, `tests/aoi/`, `tests/scripts/`, and
`tests/sources/fixtures/` for recorded responses.

---

### Task 1: Dependencies and the CRS primitives

Everything downstream reprojects, so this lands first.

**Files:**
- Modify: `pyproject.toml`
- Create: `pegmatite_prospector/sources/__init__.py`
- Create: `pegmatite_prospector/sources/crs.py`
- Create: `tests/sources/__init__.py`
- Test: `tests/sources/test_crs.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `LIDAR_CRS = "EPSG:6342"`, `WGS84 = "EPSG:4326"`, `NAD27 = "EPSG:4267"`
  - `assert_crs(actual: str, expected: str, what: str) -> None` — raises `CrsMismatch`
  - `reproject(xs, ys, src: str, dst: str) -> tuple[list[float], list[float]]`
  - `class CrsMismatch(ValueError)`

- [ ] **Step 1: Add the three dependencies**

Edit `pyproject.toml`, replacing the `dependencies` list:

```toml
dependencies = [
    "numpy>=2.0",
    "scipy>=1.14",
    "scikit-image>=0.24",
    "affine>=2.4",
    "requests>=2.32",
    "rasterio>=1.4",
    "pyproj>=3.6",
]
```

Then install:

```bash
.venv/bin/python -m pip install -e '.[dev]'
```

- [ ] **Step 2: Verify the wheels installed without a system GDAL**

```bash
.venv/bin/python -c "import rasterio, pyproj, requests; print(rasterio.__version__, rasterio.__gdal_version__, pyproj.__version__)"
```

Expected: three version numbers print. `rasterio` bundles its own GDAL, so this must succeed even
though no system GDAL is required. If it fails, stop and report — do not attempt a source build.

- [ ] **Step 3: Write the failing test**

Create `tests/sources/__init__.py` (empty) and `tests/sources/test_crs.py`:

```python
import pytest

from pegmatite_prospector.sources.crs import (
    LIDAR_CRS,
    NAD27,
    WGS84,
    CrsMismatch,
    assert_crs,
    reproject,
)


def test_the_project_crs_constants_are_the_ones_the_lidar_actually_uses():
    # These are asserted nowhere else, and getting one wrong moves every
    # candidate by tens of metres without any error surfacing. 6342 is
    # NAD83(2011) / UTM 13N, which is what CO_ArapahoRooseveltPikeNF_D23 ships.
    assert LIDAR_CRS == "EPSG:6342"
    assert WGS84 == "EPSG:4326"
    assert NAD27 == "EPSG:4267"


def test_a_matching_crs_passes_silently():
    assert assert_crs("EPSG:4326", WGS84, "test source") is None


def test_a_mismatched_crs_raises_and_names_the_source():
    # The message has to identify which adapter is wrong, because by the time
    # this fires there will be six of them.
    with pytest.raises(CrsMismatch, match="usmin"):
        assert_crs("EPSG:4326", NAD27, "usmin")


def test_nad27_to_nad83_utm_moves_a_point_by_tens_of_metres_near_topaz_point():
    # This is the trap that motivated the whole crs module: USMIN publishes
    # NAD27 while the lidar is NAD83(2011). If the shift were negligible we
    # could ignore it; it is not. Anything under 10 m here means the transform
    # is not actually being applied.
    xs, ys = reproject([-105.1191561], [39.2577683], NAD27, LIDAR_CRS)
    xs83, ys83 = reproject([-105.1191561], [39.2577683], WGS84, LIDAR_CRS)
    offset = ((xs[0] - xs83[0]) ** 2 + (ys[0] - ys83[0]) ** 2) ** 0.5
    assert 10.0 < offset < 200.0


def test_reprojecting_to_the_same_crs_is_the_identity():
    xs, ys = reproject([-105.1191561], [39.2577683], WGS84, WGS84)
    assert xs[0] == pytest.approx(-105.1191561, abs=1e-9)
    assert ys[0] == pytest.approx(39.2577683, abs=1e-9)


def test_reproject_rejects_mismatched_input_lengths():
    with pytest.raises(ValueError, match="same length"):
        reproject([1.0, 2.0], [3.0], WGS84, LIDAR_CRS)
```

- [ ] **Step 4: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/sources/test_crs.py -v
```

Expected: collection error, `ModuleNotFoundError: No module named 'pegmatite_prospector.sources'`.

- [ ] **Step 5: Write the implementation**

Create `pegmatite_prospector/sources/__init__.py` as an empty file, then
`pegmatite_prospector/sources/crs.py`:

```python
"""Coordinate reference systems at the network boundary.

Silent CRS mismatch is this project's top risk: it produces confidently wrong
answers rather than errors, in a workflow joining eight-plus sources whose
native systems disagree. So every adapter states the CRS it expects, asserts it
against what arrived, and converts explicitly. There is no implicit handling
anywhere, and no adapter is permitted to pass coordinates upward in anything
other than `LIDAR_CRS`.
"""

from functools import cache

from pyproj import Transformer

# NAD83(2011) / UTM zone 13N. The CRS of CO_ArapahoRooseveltPikeNF_D23, and the
# only projected system anything above `sources/` is allowed to see.
LIDAR_CRS = "EPSG:6342"
# Geographic. What most REST services return, and what the GPX spec mandates.
WGS84 = "EPSG:4326"
# NAD27. USMIN's WFS still publishes this; the offset from NAD83 in Colorado is
# tens of metres, against a target 2 m across.
NAD27 = "EPSG:4267"
# What USGS actually delivers for the derived 1 m DEM: NAD83 / UTM 13N, the 1986
# realization -- NOT the NAD83(2011) realization the point-cloud metadata
# declares. Verified by reading tile headers: every CO_ArapahoRooseveltPikeNF_D23
# 1 m tile reports EPSG:26913.
#
# With no NADCON5 grids installed, pyproj treats the two realizations as
# numerically identical -- measured 0.000 m offset at Topaz Point -- so no
# resampling is required and none is performed. This constant exists so the
# boundary assertion can name the value the service really sends, rather than
# being relaxed to accept whatever arrives. The distinction matters: the guard
# should keep failing on an unexpected CRS, and 26913 is not unexpected.
DELIVERED_DEM_CRS = "EPSG:26913"


class CrsMismatch(ValueError):
    """A source returned coordinates in a system its adapter did not expect."""


def assert_crs(actual, expected, what):
    """Raise unless `actual` is the CRS `what` was declared to return.

    Deliberately a string comparison rather than a `pyproj.CRS` equality test.
    An adapter declares the exact authority code it was written against, and a
    service quietly switching to an equivalent-but-different code is precisely
    the change we want to hear about rather than absorb.
    """
    if actual != expected:
        raise CrsMismatch(f"{what} returned {actual}, expected {expected}")


@cache
def _transformer(src, dst):
    # Building a Transformer costs milliseconds and adapters call this per
    # feature. `always_xy` forces lon,lat / easting,northing ordering rather
    # than the authority-declared axis order, which for EPSG:4326 is lat,lon --
    # a silent coordinate swap if left to the default.
    return Transformer.from_crs(src, dst, always_xy=True)


def reproject(xs, ys, src, dst):
    """Convert coordinate sequences from `src` to `dst`, returning lists.

    Returns `(xs, ys)` in `dst` axis order: longitude/easting first. Same-CRS
    conversion is short-circuited rather than round-tripped through pyproj,
    because pyproj can introduce sub-micron drift on an identity transform and
    tests that assert exact round-tripping are more useful than tests that
    tolerate noise.
    """
    if len(xs) != len(ys):
        raise ValueError(f"xs and ys must be the same length, got {len(xs)} and {len(ys)}")
    if src == dst:
        return list(xs), list(ys)
    out_xs, out_ys = _transformer(src, dst).transform(list(xs), list(ys))
    return list(out_xs), list(out_ys)
```

- [ ] **Step 6: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/sources/test_crs.py -v
```

Expected: 6 passed.

- [ ] **Step 7: Lint**

```bash
.venv/bin/ruff format pegmatite_prospector/sources tests/sources && .venv/bin/ruff check pegmatite_prospector/sources tests/sources
```

Expected: no errors.

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml pegmatite_prospector/sources tests/sources
git commit -m "feat(sources): add explicit CRS assertion and reprojection

Silent CRS mismatch is the project's named top risk. Every adapter will
declare the CRS it expects and convert at the boundary; nothing above
sources/ sees anything but EPSG:6342.

The NAD27 test pins the reason this module exists: USMIN's WFS publishes
EPSG:4267, and the offset near Topaz Point is tens of metres against a
2 m target."
```

---

### Task 2: The retrying HTTP layer

**Files:**
- Create: `pegmatite_prospector/sources/http.py`
- Test: `tests/sources/test_http.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces:
  - `class SourceUnavailable(RuntimeError)`
  - `classify_status(status_code) -> "ok" | "retry" | "fatal"` (pure; the testable seam)
  - `get_json(url, params, *, timeout=60.0, attempts=4, what=None) -> dict`
  - `get_text(url, params, *, timeout=60.0, attempts=4, what=None) -> str`
    (`what` names the source in error messages; defaults to the URL)
  - `assert_within_bbox(points, bbox, what) -> None` where `points` is an iterable of
    `(x, y)` and `bbox` is `(minx, miny, maxx, maxy)`; raises `SuspiciousResponse`
  - `class SuspiciousResponse(RuntimeError)`

**Note on testing:** `get_json` and `get_text` perform I/O and are **not** unit-tested — mocking
`requests` would be mocking our own boundary, which this project forbids. `assert_within_bbox` is
pure and is tested. The retry behaviour is exercised by the scripts in Tasks 9 and 10.

- [ ] **Step 1: Write the failing test**

Create `tests/sources/test_http.py`:

```python
import pytest

from pegmatite_prospector.sources.http import SuspiciousResponse, assert_within_bbox

DENVER_BOX = (-105.2, 39.2, -105.0, 39.3)


def test_points_inside_the_requested_box_pass():
    assert assert_within_bbox([(-105.1, 39.25), (-105.15, 39.28)], DENVER_BOX, "roads") is None


def test_a_point_outside_the_requested_box_raises():
    # This is the MRDS trap: mrdata.usgs.gov/mrds/mrds.json silently ignored a
    # bbox parameter and served the entire national dataset. Nothing downstream
    # could tell. Every adapter that passes a bbox has to verify it was honoured.
    with pytest.raises(SuspiciousResponse, match="mrds"):
        assert_within_bbox([(-105.1, 39.25), (-120.0, 45.0)], DENVER_BOX, "mrds")


def test_the_error_reports_how_many_points_fell_outside():
    # A single stray point is a boundary rounding artefact; thousands means the
    # filter was ignored. The count is the thing that distinguishes them, so it
    # belongs in the message.
    with pytest.raises(SuspiciousResponse, match="3 of 4"):
        assert_within_bbox(
            [(-105.1, 39.25), (-120.0, 45.0), (0.0, 0.0), (10.0, 10.0)],
            DENVER_BOX,
            "mrds",
        )


def test_an_empty_point_sequence_passes_rather_than_dividing_by_zero():
    # Emptiness is tnm.py's problem to adjudicate, not this function's. Here it
    # must simply not crash.
    assert assert_within_bbox([], DENVER_BOX, "roads") is None


def test_a_point_exactly_on_the_boundary_is_inside():
    assert assert_within_bbox([(-105.2, 39.2), (-105.0, 39.3)], DENVER_BOX, "roads") is None
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/sources/test_http.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.sources.http'`.

- [ ] **Step 3: Write the implementation**

Create `pegmatite_prospector/sources/http.py`:

```python
"""The single outbound HTTP path, and the checks every response goes through.

Two failure modes seen from real USGS and USFS services shape this module, and
neither announces itself as an error:

- A service returns HTTP 200 with an empty or truncated body. TNM did this for
  a bounding box that had returned 160 tiles twenty minutes earlier, three
  times in a row, with no error field. Read as data, that is "no tiles here".
- A service ignores a spatial filter and returns everything. MRDS did this,
  serving 697 MB for a bbox query.

So: transport failures retry and then raise, never returning a partial result
as though it were complete; and any adapter passing a bbox verifies the bbox
was honoured.
"""

import time

import requests


class SourceUnavailable(RuntimeError):
    """A source could not be reached, or returned something unusable."""


class SuspiciousResponse(RuntimeError):
    """A source answered, but the answer contradicts what was asked for."""


# Retried status codes. 429 and 5xx are transient by definition; 403 and 404 are
# not, and retrying them just delays a real error report.
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


def classify_status(status_code):
    """Return `"ok"`, `"retry"`, or `"fatal"` for an HTTP status code.

    Extracted as a pure function because it is the load-bearing decision in
    `_get`, and the only part of it testable without mocking the boundary. An
    earlier revision folded it into `_get` and called `raise_for_status()`
    inside the same `try` that catches `RequestException`; since `HTTPError`
    subclasses `RequestException`, every 404 was swallowed and retried through
    the full backoff before being reported. Measured against a real 404 on a
    slow service that cost **128.8 s** rather than the 7 s of intended sleep,
    because each retry also pays the request round-trip. Keeping the decision
    separate makes that class of mistake visible.
    """
    if status_code in _RETRY_STATUS:
        return "retry"
    if 200 <= status_code < 400:
        return "ok"
    return "fatal"


def _get(url, params, timeout, attempts, what):
    last = None
    for attempt in range(attempts):
        # `requests.get` is the only call inside the `try`, so no HTTP status
        # exception can be mistaken for a transport failure.
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except requests.RequestException as exc:
            last = str(exc)
        else:
            verdict = classify_status(response.status_code)
            if verdict == "ok":
                return response
            if verdict == "fatal":
                raise SourceUnavailable(
                    f"{what}: HTTP {response.status_code} {response.reason}, not retryable"
                )
            last = f"HTTP {response.status_code} {response.reason}"
        if attempt < attempts - 1:
            # Exponential backoff. These are public services with no SLA and
            # observed rate limiting; hammering them is how a transient outage
            # becomes a persistent one.
            time.sleep(2**attempt)
    raise SourceUnavailable(f"{what}: {attempts} attempts failed, last was {last}")


def get_json(url, params, *, timeout=60.0, attempts=4, what=None):
    """GET and parse JSON, retrying transport failures then raising."""
    what = what or url
    response = _get(url, params, timeout, attempts, what)
    try:
        return response.json()
    except ValueError as exc:
        # A 200 whose body is not JSON is a service in trouble, not a data
        # answer. Raising keeps it from being mistaken for an empty result.
        raise SourceUnavailable(f"{what}: HTTP 200 but body is not JSON ({exc})") from exc


def get_text(url, params, *, timeout=60.0, attempts=4, what=None):
    """GET and return the body as text, retrying transport failures then raising."""
    what = what or url
    return _get(url, params, timeout, attempts, what).text


def assert_within_bbox(points, bbox, what):
    """Raise unless every point falls inside `bbox`.

    `bbox` is `(minx, miny, maxx, maxy)` in the same CRS as `points`, and the
    test is inclusive of the boundary. An empty sequence passes: whether an
    empty result is legitimate is the calling adapter's judgement, not this
    function's.
    """
    minx, miny, maxx, maxy = bbox
    # Materialised before iterating twice. A generator argument would be
    # exhausted by the comprehension below, leaving `total` at zero and the
    # error message reporting "3 of 0".
    points = list(points)
    outside = [(x, y) for x, y in points if not (minx <= x <= maxx and miny <= y <= maxy)]
    if outside:
        total = len(points)
        raise SuspiciousResponse(
            f"{what}: {len(outside)} of {total} returned points fall outside the requested "
            f"bbox {bbox}; the spatial filter was not honoured. First stray: {outside[0]}"
        )
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/sources/test_http.py -v
```

Expected: 5 passed.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/sources tests/sources && .venv/bin/ruff check pegmatite_prospector/sources tests/sources
git add pegmatite_prospector/sources/http.py tests/sources/test_http.py
git commit -m "feat(sources): add the retrying HTTP path and bbox verification

Two observed failure modes drive this: a 200 with an empty body that
reads as 'no data' (TNM), and a silently ignored bbox that returns the
whole national dataset (MRDS, 697 MB).

Transport failures retry with backoff then raise, rather than returning
a partial result as complete. get_json/get_text do I/O and are not unit
tested; assert_within_bbox is pure and is."
```

---

### Task 3: The 1 km tile grid

Pure geometry. No I/O, no network, no tile names.

**Files:**
- Create: `pegmatite_prospector/aoi/__init__.py`
- Create: `pegmatite_prospector/aoi/tilegrid.py`
- Create: `tests/aoi/__init__.py`
- Test: `tests/aoi/test_tilegrid.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `TILE_SIZE_M = 1000.0`
  - `tile_cells(bbox_utm) -> list[tuple[int, int]]` — `(easting_km, northing_km)` pairs whose
    1 km cells intersect `bbox_utm = (minx, miny, maxx, maxy)` in EPSG:6342 metres
  - `cell_bounds(cell) -> tuple[float, float, float, float]`

**Why no tile names:** the LPC filename encoding (e.g. `48604345`) was **not** verified. Neighbouring
tiles `48204343`/`48204344`/`48204345` suggest four digits of easting followed by four of northing,
but 486 km + 4345 km concatenates to seven digits, not eight, so the easting field is probably
hundred-metre units — *probably* being the operative word. Synthesising a filename from an unverified
scheme would produce a confidently wrong URL. So this module computes only *bounds*, and Task 6
matches those bounds against the `boundingBox` values TNM actually returns.

- [ ] **Step 1: Write the failing test**

Create `tests/aoi/__init__.py` (empty) and `tests/aoi/test_tilegrid.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/aoi/test_tilegrid.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.aoi'`.

- [ ] **Step 3: Write the implementation**

Create `pegmatite_prospector/aoi/__init__.py` as an empty file, then
`pegmatite_prospector/aoi/tilegrid.py`:

```python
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
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/aoi/test_tilegrid.py -v
```

Expected: 7 passed.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/aoi tests/aoi && .venv/bin/ruff check pegmatite_prospector/aoi tests/aoi
git add pegmatite_prospector/aoi tests/aoi
git commit -m "feat(aoi): add the 1 km lidar tile grid as geometry

Gives an expected tile count for an AOI independent of any discovery
API, so a service returning too few tiles is distinguishable from a
smaller AOI.

Deliberately produces no tile names: the delivered filename encoding
was not verified (486 km + 4345 km is seven digits against an observed
eight), and a URL built on a guessed scheme fails confidently rather
than loudly."
```

---

### Task 4: USFS road centreline adapter

**Files:**
- Create: `pegmatite_prospector/sources/roads.py`
- Create: `tests/sources/fixtures/usfs_roads_fsr300.json`
- Test: `tests/sources/test_roads.py`

**Interfaces:**
- Consumes: `sources.crs` (`WGS84`, `LIDAR_CRS`, `assert_crs`, `reproject`), `sources.http`
  (`get_json`, `assert_within_bbox`).
- Produces:
  - `ROAD_SERVICE_URL` (str), `ROAD_SOURCE_CRS = WGS84`
  - `@dataclass(frozen=True) class RoadSegment` with fields `name: str`, `road_id: str`,
    `paths: tuple[tuple[tuple[float, float], ...], ...]` (EPSG:6342 metres),
    `gis_miles: float`, `loc_error: str`
  - `parse_roads(payload: dict, *, bbox_wgs84=None) -> list[RoadSegment]`
  - `fetch_roads(bbox_wgs84, *, name=None) -> list[RoadSegment]`
  - `class MissingFieldError(ValueError)`

- [ ] **Step 1: Record the fixture**

Capture a real response, then trim it. Run:

```bash
mkdir -p tests/sources/fixtures
curl -s -m 60 -G 'https://apps.fs.usda.gov/arcx/rest/services/EDW/EDW_RoadBasic_01/MapServer/0/query' \
  --data-urlencode 'geometry=-105.16,39.24,-105.10,39.28' \
  --data-urlencode 'geometryType=esriGeometryEnvelope' \
  --data-urlencode 'inSR=4326' --data-urlencode 'outSR=4326' \
  --data-urlencode 'spatialRel=esriSpatialRelIntersects' \
  --data-urlencode 'outFields=name,id,surface_type,oper_maint_level,loc_error,gis_miles,route_status' \
  --data-urlencode 'returnGeometry=true' --data-urlencode 'f=json' \
  -o /tmp/roads_raw.json
```

Then trim to two features — one named `RAMPART RANGE`, one other — keeping at most 12 vertices each,
so the committed fixture stays small:

```bash
.venv/bin/python - <<'PY'
import json
raw = json.load(open('/tmp/roads_raw.json'))
keep = []
for f in raw['features']:
    nm = (f['attributes'].get('name') or '').upper()
    if nm == 'RAMPART RANGE' or (nm == 'TOPAZ POINT PG' and len(keep) < 2):
        f['geometry']['paths'] = [p[:12] for p in f['geometry']['paths']]
        keep.append(f)
raw['features'] = keep[:2]
json.dump(raw, open('tests/sources/fixtures/usfs_roads_fsr300.json', 'w'), indent=1)
print('kept', [f['attributes']['name'] for f in keep[:2]])
PY
```

Expected: prints two names, one of which is `RAMPART RANGE`. If `RAMPART RANGE` is absent, the
service response changed — stop and report rather than proceeding with a fixture that cannot
exercise the name filter.

- [ ] **Step 2: Write the failing test**

Create `tests/sources/test_roads.py`:

```python
import json
from pathlib import Path

import pytest

from pegmatite_prospector.sources.roads import (
    ROAD_SOURCE_CRS,
    MissingFieldError,
    parse_roads,
)

FIXTURE = Path(__file__).parent / "fixtures" / "usfs_roads_fsr300.json"


def _payload():
    return json.loads(FIXTURE.read_text())


def test_the_service_is_declared_to_return_wgs84():
    assert ROAD_SOURCE_CRS == "EPSG:4326"


def test_rampart_range_road_is_parsed_with_its_name_populated():
    # The trap this guards: the service's fields are lowercase, and querying
    # outFields=NAME returns ten features with every name null. That looks like
    # data, so the corridor would be derived from an unnamed road picked at
    # random. The name has to be present and non-empty.
    segments = parse_roads(_payload())
    names = {s.name for s in segments}
    assert "RAMPART RANGE" in names


def test_geometry_is_reprojected_into_the_lidar_crs():
    # Parsed output must be in EPSG:6342 metres, not degrees. Longitude near
    # Topaz Point is about -105, and UTM 13N easting there is about 486000, so
    # the magnitudes are unmistakable.
    segments = parse_roads(_payload())
    x, y = segments[0].paths[0][0]
    assert 400_000 < x < 600_000
    assert 4_000_000 < y < 4_600_000


def test_a_feature_whose_name_is_null_raises_rather_than_being_kept():
    payload = _payload()
    payload["features"][0]["attributes"]["name"] = None
    with pytest.raises(MissingFieldError, match="name"):
        parse_roads(payload)


def test_a_response_missing_the_name_field_entirely_raises():
    # Distinct from a null value: this is what an outFields typo produces.
    payload = _payload()
    del payload["features"][0]["attributes"]["name"]
    with pytest.raises(MissingFieldError, match="name"):
        parse_roads(payload)


def test_an_arcgis_error_payload_raises_rather_than_parsing_as_zero_features():
    payload = {"error": {"code": 400, "message": "Unable to complete operation"}}
    with pytest.raises(MissingFieldError, match="Unable to complete operation"):
        parse_roads(payload)


def test_paths_are_hashable_so_a_segment_can_be_used_as_a_dict_key():
    # Frozen dataclasses holding lists are a silent trap: they compare fine but
    # cannot be hashed, which only surfaces at the call site that needs a set.
    segments = parse_roads(_payload())
    assert len({segments[0], segments[0]}) == 1
```

- [ ] **Step 3: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/sources/test_roads.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.sources.roads'`.

- [ ] **Step 4: Write the implementation**

Create `pegmatite_prospector/sources/roads.py`:

```python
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
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/sources/test_roads.py -v
```

Expected: 7 passed.

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/sources tests/sources && .venv/bin/ruff check pegmatite_prospector/sources tests/sources
git add pegmatite_prospector/sources/roads.py tests/sources/test_roads.py tests/sources/fixtures/usfs_roads_fsr300.json
git commit -m "feat(sources): add the USFS road centreline adapter

The corridor is defined by FSR 300, so this geometry moves the whole
AOI if it is wrong.

Guards the trap that motivated it: the service's fields are lowercase,
and querying outFields=NAME returns ten features with every name null.
That parses cleanly and is useless, so a null or absent name now raises
rather than being carried forward."
```

---

### Task 5: Corridor derivation

Pure geometry in projected metres.

**Files:**
- Create: `pegmatite_prospector/aoi/corridor.py`
- Test: `tests/aoi/test_corridor.py`

**Interfaces:**
- Consumes: nothing (pure; operates on coordinate tuples already in `LIDAR_CRS`).
- Produces:
  - `along_road_distances(path, anchor) -> list[float]`
  - `segment_within(path, anchor, half_length_m) -> list[tuple[float, float]]`
  - `buffered_bbox(points, buffer_m) -> tuple[float, float, float, float]`
  - `corridor_bbox(path, anchor, half_length_m, buffer_m) -> tuple[float, float, float, float]`

- [ ] **Step 1: Write the failing test**

Create `tests/aoi/test_corridor.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/aoi/test_corridor.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.aoi.corridor'`.

- [ ] **Step 3: Write the implementation**

Create `pegmatite_prospector/aoi/corridor.py`:

```python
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
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/aoi/test_corridor.py -v
```

Expected: 10 passed.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/aoi tests/aoi && .venv/bin/ruff check pegmatite_prospector/aoi tests/aoi
git add pegmatite_prospector/aoi/corridor.py tests/aoi/test_corridor.py
git commit -m "feat(aoi): derive a road-corridor AOI in projected metres

Distances are measured along the road, not straight-line to the anchor.
On a road that doubles back the two disagree, and straight-line
measurement would admit ground that is a long walk from anywhere you can
park -- destroying the reachability property the corridor exists for.

Arithmetic is in EPSG:6342 metres; doing it in degrees would need a
latitude scale factor at every step."
```

---

### Task 6: TNM product discovery, with the empty-response guard

**Files:**
- Create: `pegmatite_prospector/sources/tnm.py`
- Create: `tests/sources/fixtures/tnm_lpc_response.json`
- Create: `tests/sources/fixtures/tnm_empty_200.json`
- Test: `tests/sources/test_tnm.py`

**Interfaces:**
- Consumes: `sources.http` (`get_json`, `SourceUnavailable`), `sources.crs` (`WGS84`, `LIDAR_CRS`,
  `reproject`), `aoi.tilegrid` (`tile_cells`, `cell_bounds`). Note the direction of that last
  dependency: `sources/` may import from pure `aoi/`, never the reverse, so no cycle is possible.
- Produces:
  - `TNM_URL`, `TNM_SOURCE_CRS = WGS84`, `LPC_DATASET`, `DEM_1M_DATASET`
  - `@dataclass(frozen=True) class Product` with `title: str`, `download_url: str`,
    `size_bytes: int`, `bbox_wgs84: tuple[float, float, float, float]`
  - `parse_products(payload: dict) -> list[Product]` — raises `SourceUnavailable` on the
    ambiguous-empty case
  - `fetch_products(dataset: str, bbox_wgs84) -> list[Product]`
  - `missing_cells(products, bbox_utm) -> list[tuple[int, int]]`

- [ ] **Step 1: Record both fixtures**

```bash
curl -s -m 90 -G 'https://tnmaccess.nationalmap.gov/api/v1/products' \
  --data-urlencode 'datasets=Lidar Point Cloud (LPC)' \
  --data-urlencode 'bbox=-105.16,39.24,-105.10,39.28' \
  --data-urlencode 'max=3' --data-urlencode 'outputFormat=JSON' \
  -o tests/sources/fixtures/tnm_lpc_response.json
.venv/bin/python -c "
import json; d=json.load(open('tests/sources/fixtures/tnm_lpc_response.json'))
print('total:', d.get('total'), 'items:', len(d.get('items') or []))"
```

Expected: a `total` of several dozen or more and 3 items. **If it prints `total: None items: 0`, the
service is rate-limiting or down** — that is the very failure this task guards, but you cannot
record the success fixture during it. Wait and retry; do not fabricate the fixture.

The failure fixture is written by hand, because it is the exact shape observed: HTTP 200, no error
field, no `total` key, empty `items`.

```bash
printf '{"items": []}\n' > tests/sources/fixtures/tnm_empty_200.json
```

- [ ] **Step 2: Write the failing test**

Create `tests/sources/test_tnm.py`:

```python
import json
from pathlib import Path

import pytest

from pegmatite_prospector.sources.http import SourceUnavailable
from pegmatite_prospector.sources.tnm import (
    TNM_SOURCE_CRS,
    Product,
    missing_cells,
    parse_products,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _lpc():
    return json.loads((FIXTURES / "tnm_lpc_response.json").read_text())


def test_the_service_is_declared_to_return_wgs84():
    assert TNM_SOURCE_CRS == "EPSG:4326"


def test_products_carry_a_download_url_a_size_and_an_extent():
    products = parse_products(_lpc())
    assert products
    for product in products:
        assert product.download_url.startswith("https://")
        assert product.size_bytes > 0
        minx, miny, maxx, maxy = product.bbox_wgs84
        assert minx < maxx and miny < maxy


def test_an_empty_200_with_no_total_key_raises_rather_than_reporting_no_tiles():
    # The trap: TNM returned HTTP 200, no error field, zero items, for a bbox
    # that had given 160 tiles twenty minutes earlier -- three times running.
    # Read as data that means "no lidar here", which would silently shrink the
    # AOI and report clean coverage over ground never examined.
    payload = json.loads((FIXTURES / "tnm_empty_200.json").read_text())
    with pytest.raises(SourceUnavailable, match="ambiguous"):
        parse_products(payload)


def test_an_explicit_zero_total_is_accepted_as_a_genuine_empty_result():
    # The discriminator is the presence of `total`. A service that answers
    # "zero" is answering; one that omits the count has not.
    assert parse_products({"total": 0, "items": []}) == []


def test_a_total_present_but_items_missing_raises():
    with pytest.raises(SourceUnavailable, match="items"):
        parse_products({"total": 5})


def test_a_product_extent_in_metres_rather_than_degrees_raises():
    # TNM publishes no CRS field -- `extent` is the literal string "Varies" -- so
    # an authority-code assertion is impossible here. The magnitude check is the
    # strongest guarantee this API affords: projected easting lands in the
    # hundreds of thousands, far outside the geographic range.
    payload = {
        "total": 1,
        "items": [
            {
                "title": "projected by mistake",
                "downloadURL": "https://example.invalid/a.laz",
                "sizeInBytes": 1,
                "boundingBox": {
                    "minX": 486000.0,
                    "minY": 4345000.0,
                    "maxX": 487000.0,
                    "maxY": 4346000.0,
                },
            }
        ],
    }
    with pytest.raises(SourceUnavailable, match="geographic frame"):
        parse_products(payload)


def test_missing_cells_reports_grid_cells_no_product_covers():
    # The independent expectation that gives the empty-200 guard teeth: if
    # discovery returns fewer tiles than the 1 km grid predicts, the shortfall
    # is named rather than absorbed.
    covered = Product(
        title="one tile",
        download_url="https://example.invalid/a.laz",
        size_bytes=1,
        bbox_wgs84=(-105.1623, 39.2542, -105.1507, 39.2632),
    )
    # A 2x1 km bbox in UTM, of which the product above covers roughly half.
    gaps = missing_cells([covered], (486_000.0, 4_345_000.0, 488_000.0, 4_346_000.0))
    assert gaps
    assert all(isinstance(cell, tuple) and len(cell) == 2 for cell in gaps)


def test_missing_cells_is_empty_when_every_cell_is_covered():
    covering = Product(
        title="wide",
        download_url="https://example.invalid/b.laz",
        size_bytes=1,
        bbox_wgs84=(-106.0, 39.0, -104.0, 40.0),
    )
    assert missing_cells([covering], (486_000.0, 4_345_000.0, 487_000.0, 4_346_000.0)) == []
```

- [ ] **Step 3: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/sources/test_tnm.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.sources.tnm'`.

- [ ] **Step 4: Write the implementation**

Create `pegmatite_prospector/sources/tnm.py`:

```python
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
from pegmatite_prospector.sources.crs import DELIVERED_DEM_CRS, LIDAR_CRS, WGS84, reproject
from pegmatite_prospector.sources.http import SourceUnavailable, get_json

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
    service failure -- see the module docstring.
    """
    if "total" not in payload:
        raise SourceUnavailable(
            "TNM returned a response with no 'total' key: ambiguous between "
            "'no products here' and a failed request. Refusing to report zero "
            "products, because that silently shrinks the area of interest."
        )
    items = payload.get("items")
    if items is None:
        raise SourceUnavailable("TNM response has 'total' but no 'items' key")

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
            raise SourceUnavailable(
                f"TNM item {item.get('title')!r} has no usable boundingBox; tile identity "
                "comes from this field, so it cannot be defaulted"
            ) from exc
        title = str(item.get("title") or "")
        _assert_geographic(bbox, title)
        products.append(
            Product(
                title=title,
                download_url=str(item.get("downloadURL") or ""),
                size_bytes=int(item.get("sizeInBytes") or 0),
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
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/sources/test_tnm.py -v
```

Expected: 8 passed.

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/sources tests/sources && .venv/bin/ruff check pegmatite_prospector/sources tests/sources
git add pegmatite_prospector/sources/tnm.py tests/sources/test_tnm.py tests/sources/fixtures/tnm_lpc_response.json tests/sources/fixtures/tnm_empty_200.json
git commit -m "feat(sources): add TNM product discovery with an empty-response guard

TNM returned HTTP 200, no error field, no 'total' key and empty items
for a bbox that had given 160 tiles twenty minutes earlier -- three
times running. Parsed naively that reads as 'no lidar here', shrinking
the AOI silently and reporting clean coverage over unexamined ground.

The discriminator is the presence of 'total': a service answering zero
is answering, one omitting the count has not. missing_cells gives the
guard teeth by cross-checking discovery against the 1 km grid."
```

---

### Task 7: USMIN adapter, with the NAD27 conversion

**Files:**
- Create: `pegmatite_prospector/sources/usmin.py`
- Create: `tests/sources/fixtures/usmin_points_high.xml`
- Test: `tests/sources/test_usmin.py`

**Interfaces:**
- Consumes: `sources.crs` (`NAD27`, `LIDAR_CRS`, `reproject`, `assert_crs`), `sources.http`
  (`get_text`).
- Produces:
  - `USMIN_URL`, `USMIN_SOURCE_CRS = NAD27`, `USMIN_TYPENAME = "points-high"`
  - `@dataclass(frozen=True) class MineFeature` with `feature_type: str`, `easting: float`,
    `northing: float`, `quad_name: str`, `quad_date: str`, `county: str`
  - `parse_usmin(xml: str) -> list[MineFeature]`
  - `fetch_usmin(bbox_wgs84) -> list[MineFeature]`

- [ ] **Step 1: Record the fixture**

The Devils Head corridor is empty of USMIN features, so record from a box that has some, then trim
to three:

```bash
curl -s -m 60 -o /tmp/usmin_raw.xml \
 'https://mrdata.usgs.gov/services/usmin?service=WFS&version=1.0.0&request=GetFeature&typeName=points-high&bbox=-105.30,39.10,-104.95,39.40'
.venv/bin/python - <<'PY'
import re
raw = open('/tmp/usmin_raw.xml').read()
head, _, rest = raw.partition('<gml:featureMember>')
members = ('<gml:featureMember>' + rest).split('<gml:featureMember>')[1:]
kept = ''.join('<gml:featureMember>' + m for m in members[:3])
tail = '</wfs:FeatureCollection>\n'
body = kept.rsplit('</wfs:FeatureCollection>', 1)[0]
open('tests/sources/fixtures/usmin_points_high.xml', 'w').write(head + body + tail)
print('members kept:', (head + body + tail).count('<gml:featureMember>'))
PY
grep -c 'srsName="EPSG:4267"' tests/sources/fixtures/usmin_points_high.xml
```

Expected: 3 members kept, and at least one `EPSG:4267` occurrence. If the srsName is no longer 4267
the service changed datum — stop and report, because the assertion in this task is the whole point.

- [ ] **Step 2: Write the failing test**

Create `tests/sources/test_usmin.py`:

```python
from pathlib import Path

import pytest

from pegmatite_prospector.sources.crs import CrsMismatch
from pegmatite_prospector.sources.usmin import (
    USMIN_SOURCE_CRS,
    USMIN_TYPENAME,
    parse_usmin,
)

FIXTURE = Path(__file__).parent / "fixtures" / "usmin_points_high.xml"


def _xml():
    return FIXTURE.read_text()


def test_the_service_is_declared_to_publish_nad27():
    # Not a preference -- a measured hazard. USMIN serves EPSG:4267 while the
    # lidar is EPSG:6342, and the offset in Colorado is tens of metres against
    # a 2 m target. A "recall hit" without this conversion is coincidence.
    assert USMIN_SOURCE_CRS == "EPSG:4267"


def test_the_typename_is_the_one_the_service_actually_accepts():
    # typeName=points is rejected outright: the service publishes points-high,
    # points-low, and polygons.
    assert USMIN_TYPENAME == "points-high"


def test_features_are_parsed_with_type_and_provenance():
    features = parse_usmin(_xml())
    assert len(features) == 3
    for feature in features:
        assert feature.feature_type
        assert feature.quad_name


def test_coordinates_are_converted_out_of_nad27_into_the_lidar_crs():
    features = parse_usmin(_xml())
    # UTM 13N metres, not degrees.
    assert 300_000 < features[0].easting < 700_000
    assert 4_000_000 < features[0].northing < 4_600_000


def test_a_response_declaring_a_different_srs_raises():
    # If the service silently migrates to NAD83 the conversion becomes a
    # double-shift, moving every point the wrong way by the same tens of
    # metres. That must fail loudly rather than quietly re-break.
    xml = _xml().replace('srsName="EPSG:4267"', 'srsName="EPSG:4269"')
    with pytest.raises(CrsMismatch, match="usmin"):
        parse_usmin(xml)


def test_the_bounded_by_envelope_is_not_mistaken_for_a_feature_position():
    # Each featureMember carries a two-coordinate boundedBy envelope before its
    # one-coordinate point. Taking the first coordinate element yields the
    # envelope corner instead of the feature, displacing it by up to a tile.
    features = parse_usmin(_xml())
    assert len({(f.easting, f.northing) for f in features}) == len(features)


def test_an_empty_feature_collection_parses_as_no_features():
    # Genuinely meaningful here, unlike TNM: the Devils Head corridor really
    # does contain zero USMIN features, and that is a finding rather than a
    # failure.
    empty = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs">'
        "</wfs:FeatureCollection>"
    )
    assert parse_usmin(empty) == []
```

- [ ] **Step 3: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/sources/test_usmin.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.sources.usmin'`.

- [ ] **Step 4: Write the implementation**

Create `pegmatite_prospector/sources/usmin.py`:

```python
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
from pegmatite_prospector.sources.http import SourceUnavailable, get_text

USMIN_URL = "https://mrdata.usgs.gov/services/usmin"
USMIN_SOURCE_CRS = NAD27
# The service rejects `points`. It publishes points-high, points-low, and
# polygons; points-high and points-low returned identical counts on every
# bounding box tested, and points-high is the higher-confidence set.
USMIN_TYPENAME = "points-high"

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


def parse_usmin(xml):
    """Convert a WFS GetFeature response into `MineFeature`s in `LIDAR_CRS`.

    An empty collection parses as an empty list, which is a real answer here:
    the Devils Head corridor genuinely contains no USMIN features, and that is
    a finding rather than a failure.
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
        raise SourceUnavailable(
            "usmin returned features with no srsName anywhere; the source datum cannot be "
            "verified, and assuming NAD27 would silently shift every point if the service "
            "has migrated"
        )
    for srs in sorted(declared):
        assert_crs(srs, USMIN_SOURCE_CRS, "usmin")

    features = []
    for member in members:
        # Take the last single-pair coordinates element. Each member emits its
        # boundedBy envelope (two space-separated pairs) before the point.
        points = [c for c in _COORDS.findall(member) if len(c.split()) == 1]
        if not points:
            continue
        lon, lat = (float(v) for v in points[-1].split(","))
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
    return parse_usmin(get_text(USMIN_URL, params, what="usmin"))
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/sources/test_usmin.py -v
```

Expected: 7 passed.

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/sources tests/sources && .venv/bin/ruff check pegmatite_prospector/sources tests/sources
git add pegmatite_prospector/sources/usmin.py tests/sources/test_usmin.py tests/sources/fixtures/usmin_points_high.xml
git commit -m "feat(sources): add the USMIN adapter, asserting and converting NAD27

Two silent traps guarded. The service publishes EPSG:4267 against the
lidar's EPSG:6342 -- tens of metres in Colorado, against a 2 m target --
so the declared SRS is asserted before conversion, and a migration to
NAD83 raises rather than double-shifting every point.

And each featureMember emits a two-coordinate boundedBy envelope before
its one-coordinate point, so taking the first coordinates element
returns an envelope corner instead of the feature."
```

---

### Task 8: Windowed DEM reads over `/vsicurl`

**Files:**
- Create: `pegmatite_prospector/sources/dem.py`
- Test: `tests/sources/test_dem.py`

**Interfaces:**
- Consumes: `sources.crs` (`LIDAR_CRS`, `assert_crs`).
- Produces:
  - `@dataclass(frozen=True) class DemWindow` with `values` (2-D `numpy.ndarray`, float64),
    `transform` (`affine.Affine`), `cellsize: float`
  - `vsicurl_url(https_url: str) -> str`
  - `read_window(url: str, bbox_utm, *, expected_crs=LIDAR_CRS) -> DemWindow`
  - `window_around(url: str, easting: float, northing: float, half_width_m: float) -> DemWindow`

**Note:** `read_window` and `window_around` perform network I/O and are not unit-tested.
`vsicurl_url` and the `DemWindow` invariants are pure and are tested. A local-GeoTIFF test proves
the windowing and transform arithmetic without touching the network.

- [ ] **Step 1: Write the failing test**

Create `tests/sources/test_dem.py`:

```python
import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.crs import CRS

from pegmatite_prospector.sources.crs import CrsMismatch
from pegmatite_prospector.sources.dem import DemWindow, read_window, vsicurl_url


def test_an_https_url_becomes_a_vsicurl_path():
    assert (
        vsicurl_url("https://prd-tnm.s3.amazonaws.com/x/y.tif")
        == "/vsicurl/https://prd-tnm.s3.amazonaws.com/x/y.tif"
    )


def test_an_already_wrapped_url_is_left_alone():
    # Double-wrapping produces a path GDAL accepts and then fails to open, with
    # an error that does not mention the doubling.
    wrapped = "/vsicurl/https://example.invalid/a.tif"
    assert vsicurl_url(wrapped) == wrapped


def test_a_local_path_is_not_wrapped():
    assert vsicurl_url("/tmp/local.tif") == "/tmp/local.tif"


def _write_dem(path, *, crs="EPSG:6342", cellsize=1.0):
    # 100x100 m at 1 m, lower-left at UTM 486000/4345000. Values encode row+col
    # so a misread window is detectable rather than merely wrong-looking.
    rows = cols = 100
    data = np.fromfunction(lambda r, c: r * 1000.0 + c, (rows, cols), dtype="float64")
    transform = Affine(cellsize, 0.0, 486_000.0, 0.0, -cellsize, 4_345_000.0 + rows * cellsize)
    with rasterio.open(
        path, "w", driver="GTiff", height=rows, width=cols, count=1,
        dtype="float64", crs=CRS.from_string(crs), transform=transform,
    ) as dst:
        dst.write(data, 1)
    return data


def test_a_window_reads_the_requested_extent_and_reports_a_matching_transform(tmp_path):
    path = tmp_path / "dem.tif"
    _write_dem(path)
    window = read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))
    assert isinstance(window, DemWindow)
    assert window.cellsize == pytest.approx(1.0)
    assert window.values.shape == (20, 20)
    # The transform must place the window, not the whole file: its origin is the
    # window's upper-left corner. Getting this wrong georeferences every
    # candidate to the tile corner instead of its own position.
    assert window.transform.c == pytest.approx(486_010.0)
    assert window.transform.f == pytest.approx(4_345_030.0)


def test_the_transform_is_axis_aligned_and_square_as_the_detector_requires(tmp_path):
    # find_candidates rejects rotated or sheared transforms and non-square
    # pixels. Producing one here would surface as a ValueError deep in the
    # detector rather than at the read.
    path = tmp_path / "dem.tif"
    _write_dem(path)
    window = read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))
    assert window.transform.b == 0.0
    assert window.transform.d == 0.0
    assert abs(window.transform.a) == pytest.approx(abs(window.transform.e))


def test_a_raster_in_the_wrong_crs_raises_rather_than_being_read(tmp_path):
    path = tmp_path / "wrong.tif"
    _write_dem(path, crs="EPSG:4326")
    with pytest.raises(CrsMismatch):
        read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))


def test_values_come_back_as_float64_so_downstream_maths_does_not_silently_truncate(tmp_path):
    path = tmp_path / "dem.tif"
    _write_dem(path)
    window = read_window(str(path), (486_010.0, 4_345_010.0, 486_030.0, 4_345_030.0))
    assert window.values.dtype == np.float64


def test_a_window_entirely_outside_the_raster_raises(tmp_path):
    path = tmp_path / "dem.tif"
    _write_dem(path)
    with pytest.raises(ValueError, match="outside"):
        read_window(str(path), (500_000.0, 4_400_000.0, 500_100.0, 4_400_100.0))
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/sources/test_dem.py -v
```

Expected: `ModuleNotFoundError: No module named 'pegmatite_prospector.sources.dem'`.

- [ ] **Step 3: Write the implementation**

Create `pegmatite_prospector/sources/dem.py`:

```python
"""Windowed reads from the delivered 3DEP DEM, streamed rather than downloaded.

Per ADR 0001 this project streams raster data and persists only compact
vectors. GDAL's `/vsicurl/` handler fetches just the byte ranges a window needs
from a cloud-hosted GeoTIFF, so a 20 m window costs kilobytes against a 280 MB
tile.

What comes back is shaped for `detect.find_candidates`, which is strict about
its inputs for good reason: it rejects rotated or sheared transforms and
non-square pixels, because every terrain derivative assumes an axis-aligned
grid and a single scalar cell size. Failing that check here, at the read, gives
an error naming the raster; failing it later surfaces as a ValueError deep in
the detector.
"""

from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.windows import from_bounds

from pegmatite_prospector.sources.crs import LIDAR_CRS, assert_crs


@dataclass(frozen=True)
class DemWindow:
    """One windowed elevation read, ready for `terrain/` and `detect/`."""

    values: np.ndarray
    transform: object  # affine.Affine
    cellsize: float


def vsicurl_url(https_url):
    """Wrap an HTTPS URL for GDAL's `/vsicurl/` handler, idempotently.

    Double-wrapping yields a path GDAL accepts and then fails to open, with an
    error that never mentions the doubling; local paths are passed through so
    tests and cached tiles use the same code path as the network.
    """
    if https_url.startswith("/vsicurl/"):
        return https_url
    if https_url.startswith(("http://", "https://")):
        return f"/vsicurl/{https_url}"
    return https_url


def read_window(url, bbox_utm, *, expected_crs=LIDAR_CRS):
    """Read the `bbox_utm` extent of a raster as a `DemWindow`.

    `bbox_utm` is `(minx, miny, maxx, maxy)` in `expected_crs`. The raster's own
    CRS is asserted rather than reprojected: resampling a DEM to fix a datum
    mismatch would smooth exactly the 0.3 m microtopography this project hunts,
    so a mismatch is an error to report, not one to paper over.
    """
    with rasterio.open(vsicurl_url(url)) as src:
        assert_crs(str(src.crs), expected_crs, f"DEM {url}")

        pixel_width, pixel_height = abs(src.transform.a), abs(src.transform.e)
        if src.transform.b != 0.0 or src.transform.d != 0.0:
            raise ValueError(
                f"DEM {url} has a rotated or sheared transform "
                f"(b={src.transform.b}, d={src.transform.d}); terrain derivatives "
                "assume an axis-aligned grid"
            )
        if not np.isclose(pixel_width, pixel_height, rtol=1e-6):
            raise ValueError(
                f"DEM {url} has non-square pixels {pixel_width} x {pixel_height}; "
                "a single cellsize cannot describe them"
            )

        window = from_bounds(*bbox_utm, transform=src.transform)
        # Round to whole pixels so the returned transform lands on a cell edge.
        # A fractional offset makes the window transform disagree with the
        # source grid, and every metric attribute inherits the error.
        window = window.round_offsets().round_lengths()
        if window.width <= 0 or window.height <= 0:
            raise ValueError(f"requested window {bbox_utm} is outside DEM {url}")

        values = src.read(1, window=window, boundless=False).astype(np.float64)
        if values.size == 0:
            raise ValueError(f"requested window {bbox_utm} is outside DEM {url}")
        return DemWindow(
            values=values,
            transform=src.window_transform(window),
            cellsize=float(pixel_width),
        )


def window_around(url, easting, northing, half_width_m, *, expected_crs=LIDAR_CRS):
    """Read a square window of side `2 * half_width_m` centred on a point.

    `expected_crs` is threaded through rather than fixed, because the delivered
    1 m DEM declares `DELIVERED_DEM_CRS` while rasters this project derives from
    the point cloud declare `LIDAR_CRS`. The assertion must name whichever is
    genuinely expected at the call site; defaulting it away would turn a real
    guard into a rubber stamp.
    """
    return read_window(
        url,
        (
            easting - half_width_m,
            northing - half_width_m,
            easting + half_width_m,
            northing + half_width_m,
        ),
        expected_crs=expected_crs,
    )
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/sources/test_dem.py -v
```

Expected: 8 passed.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff format pegmatite_prospector/sources tests/sources && .venv/bin/ruff check pegmatite_prospector/sources tests/sources
git add pegmatite_prospector/sources/dem.py tests/sources/test_dem.py
git commit -m "feat(sources): stream windowed DEM reads over /vsicurl

Per ADR 0001, raster data is streamed and only vectors persist: a 20 m
window costs kilobytes against a 280 MB tile.

CRS is asserted rather than reprojected. Resampling a DEM to fix a datum
mismatch would smooth away exactly the 0.3 m microtopography being
hunted, so a mismatch is an error to report. Rotation, shear, and
non-square pixels are rejected here rather than deep inside the
detector."
```

---

### Task 9: The corridor derivation script and the download gate

**Files:**
- Create: `scripts/__init__.py`, `scripts/derive_corridor.py`
- Create: `tests/scripts/__init__.py`
- Modify: `.gitignore` (add `data/` if absent)
- Test: `tests/scripts/test_download_gate.py`

**Interfaces:**
- Consumes: `sources.roads.fetch_roads`, `sources.tnm.fetch_products`/`missing_cells`,
  `aoi.corridor.corridor_bbox`, `aoi.tilegrid.tile_cells`, `sources.crs.reproject`.
- Produces:
  - `format_download_bill(products, missing) -> str` (pure, tested)
  - `TOPAZ_POINT_WGS84 = (-105.1191561, 39.2577683)`
  - `main(argv=None) -> int` — prints the bill and **exits without downloading**

- [ ] **Step 1: Write the failing test**

Create `tests/scripts/test_download_gate.py`:

```python
import pytest

from pegmatite_prospector.sources.tnm import Product
from scripts.derive_corridor import TOPAZ_POINT_WGS84, format_download_bill


def _product(name, size):
    return Product(
        title=name,
        download_url=f"https://example.invalid/{name}.laz",
        size_bytes=size,
        bbox_wgs84=(-105.16, 39.25, -105.15, 39.26),
    )


def test_the_anchor_is_topaz_point_picnic_area():
    # Verified against USGS/GNIS-derived sources: 8809 ft, Devils Head quad,
    # also known as Virgins Bath Picnic Ground. Hardcoded deliberately -- it is
    # the one input a human supplies, and it belongs somewhere reviewable.
    lon, lat = TOPAZ_POINT_WGS84
    assert lon == pytest.approx(-105.1191561)
    assert lat == pytest.approx(39.2577683)


def test_the_bill_reports_tile_count_and_total_size_in_gigabytes():
    bill = format_download_bill([_product("a", 60_000_000), _product("b", 94_000_000)], [])
    assert "2 tiles" in bill
    assert "0.15 GB" in bill


def test_the_bill_states_plainly_that_nothing_has_been_downloaded():
    # This string is the gate. Per ADR 0001 the script reports and stops, and a
    # reader must not be left wondering whether bytes already moved.
    bill = format_download_bill([_product("a", 1)], [])
    assert "no data has been downloaded" in bill.lower()


def test_missing_grid_cells_are_reported_prominently_rather_than_omitted():
    # A discovery response short of the tile grid's expectation is the
    # empty-200 failure showing up partially. Silently billing for the tiles
    # that did come back would hide it.
    bill = format_download_bill([_product("a", 1)], [(486, 4345), (487, 4345)])
    assert "2 grid cells" in bill
    assert "WARNING" in bill


def test_a_complete_response_says_so_instead_of_warning():
    bill = format_download_bill([_product("a", 1)], [])
    assert "WARNING" not in bill


def test_an_empty_product_list_does_not_report_a_zero_byte_download_as_fine():
    bill = format_download_bill([], [(486, 4345)])
    assert "WARNING" in bill
    assert "0 tiles" in bill
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/scripts/test_download_gate.py -v
```

Expected: `ModuleNotFoundError: No module named 'scripts'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/__init__.py` and `tests/scripts/__init__.py` as empty files, then
`scripts/derive_corridor.py`.

The two `__init__.py` files are load-bearing for the import in the test above. `tests/` and
`tests/aoi/` already carry one, so pytest uses prepend import mode and inserts the first parent
directory *without* an `__init__.py` — the repository root — onto `sys.path`. That is what makes
`import scripts` resolve. `scripts` is deliberately not in
`[tool.setuptools.packages.find].include`, so it is never installed as part of the package; it is
importable in the test session only.

```bash
mkdir -p scripts tests/scripts
touch scripts/__init__.py tests/scripts/__init__.py
```

Then `scripts/derive_corridor.py`:

```python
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

from pegmatite_prospector.aoi.corridor import corridor_bbox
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
    parser.add_argument("--half-length", type=float, default=3000.0,
                        help="metres of road each way from the anchor (default 3000)")
    parser.add_argument("--buffer", type=float, default=400.0,
                        help="metres each side of the road (default 400)")
    args = parser.parse_args(argv)

    lon, lat = TOPAZ_POINT_WGS84
    pad = ROAD_SEARCH_PAD_DEG
    search_box = (lon - pad, lat - pad, lon + pad, lat + pad)

    print(f"Fetching {ROAD_NAME} centreline...", file=sys.stderr)
    segments = fetch_roads(search_box, name=ROAD_NAME)
    if not segments:
        print(f"ERROR: no road named {ROAD_NAME} found near the anchor.", file=sys.stderr)
        return 1
    path = max((p for s in segments for p in s.paths), key=len)
    print(f"  {len(path)} vertices", file=sys.stderr)

    anchor_xs, anchor_ys = reproject([lon], [lat], WGS84, LIDAR_CRS)
    anchor = (anchor_xs[0], anchor_ys[0])
    bbox_utm = corridor_bbox(path, anchor, args.half_length, args.buffer)
    width_km = (bbox_utm[2] - bbox_utm[0]) / 1000.0
    height_km = (bbox_utm[3] - bbox_utm[1]) / 1000.0
    cells = tile_cells(bbox_utm)
    print(
        f"  corridor {width_km:.1f} x {height_km:.1f} km "
        f"= {width_km * height_km:.1f} km2, {len(cells)} grid cells",
        file=sys.stderr,
    )

    xs, ys = reproject(
        [bbox_utm[0], bbox_utm[2]], [bbox_utm[1], bbox_utm[3]], LIDAR_CRS, WGS84
    )
    bbox_wgs84 = (xs[0], ys[0], xs[1], ys[1])

    print(f"Discovering lidar tiles for {LIDAR_PROJECT}...", file=sys.stderr)
    products = fetch_products(LPC_DATASET, bbox_wgs84, project=LIDAR_PROJECT)
    print(format_download_bill(products, missing_cells(products, bbox_utm)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/scripts/test_download_gate.py -v
```

Expected: 6 passed.

- [ ] **Step 5: Ensure `data/` is gitignored**

```bash
grep -qE '^data/' .gitignore || printf 'data/\n' >> .gitignore
grep -nE '^(data/|\*\.laz|\*\.tif|\*\.gpkg)' .gitignore
```

Expected: `data/` and the raster/vector patterns all present.

- [ ] **Step 6: Run the script against the live services**

```bash
.venv/bin/python -m scripts.derive_corridor --half-length 3000 --buffer 400
```

Expected: a corridor near 2.0 × 4.6 km / ~9.3 km², around 18 grid cells, and a bill of roughly
2.0–2.6 GB (real D23 tiles here average ~128 MB, not the 75 MB used for the earlier
back-of-envelope estimate). **Record the actual figures in the commit message.** If discovery reports missing cells,
do not proceed to Task 10 — investigate whether the shortfall is real coverage or the empty-200
failure. If TNM raises `SourceUnavailable`, that is the guard working; retry later.

- [ ] **Step 7: Lint and commit**

```bash
.venv/bin/ruff format scripts tests/scripts && .venv/bin/ruff check scripts tests/scripts
git add scripts/__init__.py scripts/derive_corridor.py tests/scripts/__init__.py tests/scripts/test_download_gate.py .gitignore
git commit -m "feat(scripts): derive the Topaz Point corridor and gate the download

Resolves FSR 300, trims to the along-road limit, buffers, and reports
the tile count and byte total -- then stops. Per ADR 0001 downloading is
a separate deliberate act by a human who has read the number, because
the batholith bbox holds 9,188 tiles and ~1.1 TB.

Reports grid cells that discovery covered with no product, so a
discovery response short of the tile grid's expectation is named rather
than billed around."
```

---

### Task 10: The desk-only sanity check

The gate on Plan 2. Runs the existing detector against mapped features on a streamed DEM.

**Files:**
- Create: `scripts/sanity_check_mapped_features.py`
- Test: `tests/scripts/test_sanity_report.py`

**Interfaces:**
- Consumes: `sources.usmin.fetch_usmin`, `sources.tnm.fetch_products`, `sources.dem.window_around`,
  `detect.candidates.find_candidates`, `detect.config.DetectConfig`.
- Produces:
  - `nearest_candidate_distance(candidates, easting, northing) -> float | None`
  - `format_sanity_report(rows) -> str` where each row is a dict with keys
    `feature_type`, `quad_name`, `easting`, `northing`, `n_candidates`, `nearest_m`, `note`
  - `main(argv=None) -> int`

**What this can and cannot establish.** If the detector reports nothing at a mapped hundred-metre
open-pit mine, something is broken and we learn it before paying for PDAL and tiles. A hit proves
almost nothing: the features are the wrong size class, the delivered DEM carries the ground
classification this project rejected, and USMIN positions are ±12–40 m. **The report must say so in
its own output**, so a later reader cannot mistake it for validation.

- [ ] **Step 1: Write the failing test**

Create `tests/scripts/test_sanity_report.py`:

```python
from pegmatite_prospector.detect.candidates import Candidate
from pegmatite_prospector.detect.morphometry import Depression
from scripts.sanity_check_mapped_features import (
    format_sanity_report,
    nearest_candidate_distance,
)


def _candidate(easting, northing):
    """A real Candidate at a given position. No test doubles.

    `nearest_candidate_distance` reads only the position, but both dataclasses
    are plain and frozen, so constructing genuine ones costs a few lines and
    keeps the test honest about the type it consumes -- and it fails loudly if
    either dataclass gains a required field.
    """
    return Candidate(
        easting=easting,
        northing=northing,
        depression=Depression(
            label=1,
            centroid_rc=(10.0, 10.0),
            area_m2=4.0,
            max_depth_m=0.4,
            volume_m3=1.0,
            equivalent_diameter_m=2.3,
            elongation=0.9,
            mean_slope_deg=8.0,
        ),
        spoil=None,
        paired=False,
        coverage_confidence=None,
        spoil_easting=None,
        spoil_northing=None,
    )


def test_nearest_distance_is_none_when_nothing_was_detected():
    assert nearest_candidate_distance([], 486_000.0, 4_345_000.0) is None


def test_nearest_distance_picks_the_closest_candidate():
    candidates = [_candidate(486_030.0, 4_345_000.0), _candidate(486_010.0, 4_345_000.0)]
    assert nearest_candidate_distance(candidates, 486_000.0, 4_345_000.0) == 10.0


def test_the_report_states_that_a_hit_is_not_validation():
    # The asymmetry is the whole point of this check, and a reader six months
    # from now will have only this output. It has to carry its own caveat.
    report = format_sanity_report(
        [{
            "feature_type": "Open Pit Mine", "quad_name": "Dakan Mountain",
            "easting": 486_000.0, "northing": 4_345_000.0,
            "n_candidates": 3, "nearest_m": 12.4, "note": "",
        }]
    )
    lowered = report.lower()
    assert "cannot" in lowered
    assert "broken" in lowered


def test_a_feature_with_no_candidates_is_flagged_rather_than_listed_quietly():
    report = format_sanity_report(
        [{
            "feature_type": "Open Pit Mine", "quad_name": "Devils Head",
            "easting": 486_000.0, "northing": 4_345_000.0,
            "n_candidates": 0, "nearest_m": None, "note": "",
        }]
    )
    assert "NO DETECTION" in report


def test_the_report_summarises_how_many_features_produced_nothing():
    rows = [
        {"feature_type": "a", "quad_name": "q", "easting": 1.0, "northing": 2.0,
         "n_candidates": 0, "nearest_m": None, "note": ""},
        {"feature_type": "b", "quad_name": "q", "easting": 1.0, "northing": 2.0,
         "n_candidates": 2, "nearest_m": 5.0, "note": ""},
    ]
    assert "1 of 2" in format_sanity_report(rows)


def test_an_empty_row_list_reports_that_no_features_were_testable():
    assert "no features" in format_sanity_report([]).lower()
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
.venv/bin/python -m pytest tests/scripts/test_sanity_report.py -v
```

Expected: `ModuleNotFoundError: No module named 'scripts.sanity_check_mapped_features'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/sanity_check_mapped_features.py`:

```python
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
from pegmatite_prospector.sources.crs import LIDAR_CRS, WGS84, reproject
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
    distances = [
        math.hypot(c.easting - easting, c.northing - northing) for c in candidates
    ]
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
            rows.append({
                "feature_type": feature.feature_type, "quad_name": feature.quad_name,
                "easting": feature.easting, "northing": feature.northing,
                "n_candidates": 0, "nearest_m": None, "note": "no DEM tile covers this feature",
            })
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
            candidates = find_candidates(
                window.values, window.cellsize, window.transform, config
            )
        except Exception as exc:  # noqa: BLE001
            # A per-feature failure must not end the run: 11 identical notes made the
            # CRS bug's systematic nature obvious, where crashing on the first
            # feature would have looked like one bad tile. The noqa is required --
            # BLE001 is in ruff 0.16.1's default rule set, so removing it fails
            # `ruff check` even though this pyproject.toml selects no rules
            # explicitly.
            candidates = []
            note = f"{type(exc).__name__}: {exc}"

        rows.append({
            "feature_type": feature.feature_type, "quad_name": feature.quad_name,
            "easting": feature.easting, "northing": feature.northing,
            "n_candidates": len(candidates),
            "nearest_m": nearest_candidate_distance(
                candidates, feature.easting, feature.northing
            ),
            "note": note,
        })

    print(format_sanity_report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
.venv/bin/python -m pytest tests/scripts/test_sanity_report.py -v
```

Expected: 6 passed.

- [ ] **Step 5: Run the whole suite, confirming nothing regressed**

```bash
.venv/bin/python -m pytest -q
```

Expected: the 70 pre-existing tests plus this plan's new tests, all passing. If any pre-existing
test fails, stop — this plan must not touch `terrain/` or `detect/`.

- [ ] **Step 6: Run the sanity check against the live services**

```bash
.venv/bin/python -m scripts.sanity_check_mapped_features
```

**This is the gate on Plan 2.** Record the output verbatim in the commit message. Interpretation:

- Most features producing candidates → nothing obviously broken; Plan 2 is worth starting.
- **Every** feature producing zero candidates → a real finding. Report it and stop. Do not begin
  Plan 2, and do not adjust `DetectConfig` to make candidates appear; the cause needs diagnosing
  first, and the likeliest ones are the 1 m cell size against `min_diameter_m`, or the delivered
  DEM's ground classification.
- Per-feature exceptions in the `note` column → read them before drawing any conclusion; a CRS or
  window error is a bug in this plan, not a detector result.

- [ ] **Step 7: Lint and commit**

```bash
.venv/bin/ruff format scripts tests/scripts && .venv/bin/ruff check scripts tests/scripts
git add scripts/sanity_check_mapped_features.py tests/scripts/test_sanity_report.py
git commit -m "feat(scripts): add the desk-only detector sanity check

Streams small windows of the delivered 1 m DEM at each mapped USMIN
feature near Devil's Head and runs the detector unchanged. No download,
no PDAL. This is the gate on Plan 2.

The report carries its own caveat, because a later reader will have only
the output: a hit establishes almost nothing (wrong size class, rejected
ground classification, +/-12-40 m positions), while silence at a mapped
hundred-metre open pit means something is broken. It can demonstrate the
detector is broken; it cannot demonstrate it is good."
```

---

## What this plan does not build

Recorded so the omissions stay visible rather than becoming assumptions:

- **`sources/lidar.py` and `sources/landstatus.py`.** The spec describes Plan 1 as "the six
  adapters"; this plan builds four (`tnm`, `roads`, `usmin`, `dem`) plus `crs` and `http`. The other
  two are deliberately held back, because each is unbuildable without its consumer:
  `lidar.py` is LAZ fetch plus a PDAL pipeline, and PDAL is Plan 2's subject; `landstatus.py`'s parse
  contract is determined by what the `landstatus/` categorical layer needs, which is Plan 3. Writing
  either now would mean guessing at an interface and then rewriting it. Both endpoint sets are
  already verified in the spec's appendix, so neither carries discovery risk.
- **Any PDAL, SMRF, or DTM work.** Plan 2, gated on Task 10's result.
- **Any bulk download.** Task 9 reports the bill and stops. Fetching tiles is a human act after
  reading the number.
- **`landstatus/`, `targets/`, `fieldkit/`, transect placement.** Plan 3.
- **`evidence/`, `rank/`, the G2 novelty term.** Deferred by the spec.
- **The MLRS claims adapter.** BLM publishes no GIS service for mining claims; the retrieval route
  is an open research task. Claims only ever flag rather than mask, so nothing here needs them.
- **Withdrawal boundaries.** Unresolved from the land-status spec; affected targets classify
  `unknown`, which fails safe.
- **Tile name synthesis.** The filename encoding was not verified. Tile identity comes from TNM's
  reported extent; the grid supplies only an expected count.
- **Retry tuning against real rate limits.** The backoff is a reasonable default, not a measured
  one. TNM's limits are undocumented and were hit during design; if Task 9 or 10 trips them
  repeatedly, that is a finding for the roadmap.
- **`points-low` and `polygons` from USMIN.** Both returned identical counts to `points-high` on
  every box tested; only `points-high` is wired up.

## Notes for the next plan

Carry these forward into Plan 2 rather than rediscovering them:

- `find_candidates` requires an axis-aligned, square-pixel transform and a `cellsize` matching it to
  within `1e-6` relative. `sources.dem.read_window` already enforces this at the read.
- `coverage_confidence` returns `None` for every candidate when `ground_return_counts` is `None`.
  Plan 2 supplies real counts from the point cloud, and the per-cell noise raster from the spec's
  DTM section attaches at the same seam.
- Plan 2's first task should be **C13** — hoisting `local_relief` out of `find_spoil` — before the
  corridor is ever run whole, because five DTM configurations times ~14 minutes is the difference
  between an afternoon and a day.
