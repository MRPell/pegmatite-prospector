# terrain/ + detect/ Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a rule-based prospect-pit detector that provably recovers pits of known geometry from synthetic DEMs, retiring the project's largest technical risk before any network code exists.

**Architecture:** Two pure-function packages. `terrain/` takes a DEM array plus a cell size and returns derivative arrays. `detect/` takes those derivatives and returns candidate records. Neither performs I/O, neither reads a file, and every test constructs its own DEM in memory. The critical component is pit–spoil pairing: a prospect pit has an adjacent mound of displaced material, and that paired signature is the main discriminator against treefall pits, boulder hollows, and drainage features.

**Tech Stack:** Python 3.12, numpy, scipy, scikit-image, affine, pytest, ruff.

## Global Constraints

- Python **3.12** exactly. The system default is 3.14.4, which predates reliable prebuilt `rasterio`/`GDAL`/`PDAL` wheels. Pin 3.12 in `pyproject.toml`.
- `terrain/` and `detect/` perform **no I/O**. No file reads, no network, no logging to disk. Array in, array out.
- **Detection thresholds live in a config dataclass, never as literals in function bodies.** Each revision must be a reviewable diff.
- **No mocking of internal code.** These modules have no external dependencies to fake; every test uses real arrays.
- **No test data files.** `data/` is gitignored and fixtures are too large to commit. Every test builds its DEM synthetically.
- Cell size is passed explicitly to every function that needs it. There is no global and no DEM class.
- Elevation units are metres; `cellsize` is metres per pixel. Phase (a) runs at 0.5 m.

---

### Task 1: Project scaffolding and synthetic DEM builders

**Files:**
- Create: `pyproject.toml`
- Create: `pegmatite_prospector/__init__.py`
- Create: `pegmatite_prospector/terrain/__init__.py`
- Create: `pegmatite_prospector/detect/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/synthetic.py`
- Test: `tests/test_synthetic.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `flat(shape, z) -> np.ndarray`, `add_pit(dem, cellsize, center_rc, diameter, depth) -> np.ndarray`, `add_mound(dem, cellsize, center_rc, diameter, height) -> np.ndarray`, `add_plane(dem, cellsize, dzdx, dzdy) -> np.ndarray`, `add_noise(dem, sigma, seed) -> np.ndarray`, `paraboloid_volume(diameter, amplitude) -> float`. Every later task builds its fixtures from these.

- [ ] **Step 1: Create the venv and `pyproject.toml`**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
```

`pyproject.toml`:

```toml
[project]
name = "pegmatite-prospector"
version = "0.1.0"
requires-python = "==3.12.*"
dependencies = [
    "numpy>=2.0",
    "scipy>=1.14",
    "scikit-image>=0.24",
    "affine>=2.4",
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "ruff>=0.6"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["pegmatite_prospector*"]

[tool.ruff]
line-length = 100

[tool.pytest.ini_options]
testpaths = ["tests"]
```

```bash
.venv/bin/python -m pip install -e ".[dev]"
```

- [ ] **Step 2: Write the failing test for the synthetic builders**

`tests/test_synthetic.py`:

```python
import numpy as np

from tests.synthetic import add_mound, add_pit, add_plane, flat


def test_flat_is_constant():
    dem = flat((50, 50), z=2000.0)
    assert dem.shape == (50, 50)
    assert np.allclose(dem, 2000.0)


def test_pit_reaches_full_depth_at_centre_and_is_undisturbed_at_the_rim():
    dem = add_pit(flat((100, 100)), cellsize=0.5, center_rc=(50, 50), diameter=4.0, depth=0.6)
    assert dem[50, 50] == 2000.0 - 0.6
    # 2.0 m from centre is the rim of a 4 m pit: displacement has fallen to zero.
    assert np.isclose(dem[50, 54], 2000.0, atol=1e-9)
    assert dem.min() == 2000.0 - 0.6


def test_mound_is_the_inverse_of_a_pit():
    dem = add_mound(flat((100, 100)), cellsize=0.5, center_rc=(50, 50), diameter=4.0, height=0.6)
    assert dem[50, 50] == 2000.0 + 0.6
    assert dem.max() == 2000.0 + 0.6


def test_plane_has_the_requested_gradient():
    dem = add_plane(flat((50, 50)), cellsize=0.5, dzdx=0.25, dzdy=0.0)
    # One column step is 0.5 m, so elevation rises 0.125 m per column.
    assert np.isclose(dem[10, 11] - dem[10, 10], 0.125)
    assert np.isclose(dem[11, 10] - dem[10, 10], 0.0)
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_synthetic.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'tests.synthetic'`

- [ ] **Step 4: Implement the builders**

`tests/synthetic.py`:

```python
"""Synthetic DEM builders.

Every terrain and detect test constructs its input here. Real data never enters
the test suite: fixtures would be gigabytes and `data/` is gitignored.
"""

import numpy as np


def flat(shape=(200, 200), z=2000.0):
    """A featureless DEM at constant elevation `z` metres."""
    return np.full(shape, float(z))


def _radial_distance(shape, cellsize, center_rc):
    rows = np.arange(shape[0])[:, None]
    cols = np.arange(shape[1])[None, :]
    return np.hypot((rows - center_rc[0]) * cellsize, (cols - center_rc[1]) * cellsize)


def _paraboloid(dem, cellsize, center_rc, diameter, amplitude):
    """Add a rotationally symmetric paraboloid of the given peak amplitude.

    Displacement is `amplitude` at the centre and falls smoothly to zero at the
    rim, which is what a slumped hand-dug pit or a dumped spoil pile looks like
    once it has weathered. Signed volume is 0.5 * pi * r**2 * amplitude.
    """
    radius = diameter / 2.0
    dist = _radial_distance(dem.shape, cellsize, center_rc)
    inside = dist <= radius
    out = dem.copy()
    out[inside] += amplitude * (1.0 - (dist[inside] / radius) ** 2)
    return out


def add_pit(dem, cellsize, center_rc, diameter, depth):
    """A circular depression `depth` metres deep at its centre."""
    return _paraboloid(dem, cellsize, center_rc, diameter, -abs(depth))


def add_mound(dem, cellsize, center_rc, diameter, height):
    """A circular mound `height` metres tall at its centre."""
    return _paraboloid(dem, cellsize, center_rc, diameter, abs(height))


def paraboloid_volume(diameter, amplitude):
    """Volume of the solid produced by `add_pit`/`add_mound`, in cubic metres."""
    return 0.5 * np.pi * (diameter / 2.0) ** 2 * abs(amplitude)


def add_plane(dem, cellsize, dzdx, dzdy):
    """Tilt the DEM by the given gradients, in metres of rise per metre."""
    rows = np.arange(dem.shape[0])[:, None] * cellsize
    cols = np.arange(dem.shape[1])[None, :] * cellsize
    return dem + cols * dzdx + rows * dzdy


def add_noise(dem, sigma, seed):
    """Add Gaussian noise. `seed` is required: no test may be irreproducible."""
    rng = np.random.default_rng(seed)
    return dem + rng.normal(0.0, sigma, dem.shape)
```

`pegmatite_prospector/__init__.py`, `pegmatite_prospector/terrain/__init__.py`, `pegmatite_prospector/detect/__init__.py`, and `tests/__init__.py` are empty files.

- [ ] **Step 5: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_synthetic.py -v`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml pegmatite_prospector tests
git commit -m "feat: scaffold package and synthetic DEM builders"
```

---

### Task 2: Local relief model

**Files:**
- Create: `pegmatite_prospector/terrain/relief.py`
- Test: `tests/terrain/test_relief.py`

**Interfaces:**
- Consumes: `tests.synthetic`.
- Produces: `local_relief(dem, cellsize, smoothing_radius=5.0) -> np.ndarray`. `detect/pairing.py` depends on this to find spoil mounds.

- [ ] **Step 1: Write the failing test**

`tests/terrain/test_relief.py` (create `tests/terrain/__init__.py`, empty):

```python
import numpy as np

from pegmatite_prospector.terrain.relief import local_relief
from tests.synthetic import add_pit, add_plane, flat


def test_flat_ground_has_no_relief():
    lrm = local_relief(flat((100, 100)), cellsize=0.5)
    assert np.allclose(lrm, 0.0, atol=1e-9)


def test_a_uniform_slope_is_removed_as_regional_trend():
    dem = add_plane(flat((200, 200)), cellsize=0.5, dzdx=0.3, dzdy=0.2)
    lrm = local_relief(dem, cellsize=0.5)
    # Interior only: the filter has no data beyond the edge, so borders are unreliable.
    assert np.abs(lrm[40:-40, 40:-40]).max() < 0.02


def test_a_pit_survives_trend_removal_on_a_slope():
    dem = add_plane(flat((200, 200)), cellsize=0.5, dzdx=0.3, dzdy=0.2)
    dem = add_pit(dem, cellsize=0.5, center_rc=(100, 100), diameter=4.0, depth=0.6)
    lrm = local_relief(dem, cellsize=0.5)
    # Smoothing attenuates the trough, so require most of the depth, not all of it.
    assert lrm[100, 100] < -0.4
    assert abs(lrm[100, 160]) < 0.02
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/terrain/test_relief.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'pegmatite_prospector.terrain.relief'`

- [ ] **Step 3: Implement**

`pegmatite_prospector/terrain/relief.py`:

```python
"""Local relief: elevation with the regional trend removed."""

import numpy as np
from scipy.ndimage import gaussian_filter


def local_relief(dem, cellsize, smoothing_radius=5.0):
    """Return `dem` minus a smoothed version of itself, in metres.

    A high-pass filter. Positive values are mounds, negative are hollows, and
    hillslope gradient cancels out, which is what lets a 0.4 m pit stay visible
    on ground that drops 30 m across the tile.

    `smoothing_radius` is in metres and must exceed the features being hunted;
    anything smaller filters away the signal along with the trend. At 0.5 m
    cells the default passes metre-scale pits and rejects hillslope form.

    This is trend removal by Gaussian high-pass, not Hesse's full LRM (which
    interpolates a purged surface through zero crossings). The simpler form is
    sufficient for feeding a morphometric detector and has one tunable instead
    of four. Roadmap M2 is where that assumption gets tested.
    """
    sigma_px = smoothing_radius / cellsize
    return dem - gaussian_filter(dem, sigma=sigma_px, mode="nearest")
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/terrain/test_relief.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add pegmatite_prospector/terrain/relief.py tests/terrain
git commit -m "feat(terrain): add local relief model"
```

---

### Task 3: Slope

**Files:**
- Create: `pegmatite_prospector/terrain/slope.py`
- Test: `tests/terrain/test_slope.py`

**Interfaces:**
- Consumes: `tests.synthetic`.
- Produces: `slope_degrees(dem, cellsize) -> np.ndarray`. `detect/morphometry.py` uses it to reject depressions on ground too steep to hold a hand-dug pit.

- [ ] **Step 1: Write the failing test**

```python
import numpy as np

from pegmatite_prospector.terrain.slope import slope_degrees
from tests.synthetic import add_plane, flat


def test_flat_ground_is_zero_degrees():
    assert np.allclose(slope_degrees(flat((50, 50)), cellsize=0.5), 0.0)


def test_a_known_gradient_gives_the_arctangent():
    dem = add_plane(flat((50, 50)), cellsize=0.5, dzdx=0.5, dzdy=0.0)
    slope = slope_degrees(dem, cellsize=0.5)
    assert np.allclose(slope[5:-5, 5:-5], np.degrees(np.arctan(0.5)))


def test_gradient_direction_does_not_change_magnitude():
    down_x = slope_degrees(add_plane(flat((50, 50)), 0.5, dzdx=0.5, dzdy=0.0), 0.5)
    down_y = slope_degrees(add_plane(flat((50, 50)), 0.5, dzdx=0.0, dzdy=0.5), 0.5)
    assert np.isclose(down_x[25, 25], down_y[25, 25])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/terrain/test_slope.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement**

`pegmatite_prospector/terrain/slope.py`:

```python
"""Slope from a DEM."""

import numpy as np


def slope_degrees(dem, cellsize):
    """Return slope in degrees from horizontal.

    `np.gradient` yields the derivative along rows first, then columns; both
    are metres of rise per metre of run once `cellsize` is supplied.
    """
    dz_drow, dz_dcol = np.gradient(dem, cellsize)
    return np.degrees(np.arctan(np.hypot(dz_dcol, dz_drow)))
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/terrain/test_slope.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add pegmatite_prospector/terrain/slope.py tests/terrain/test_slope.py
git commit -m "feat(terrain): add slope"
```

---

### Task 4: Curvature

**Files:**
- Create: `pegmatite_prospector/terrain/curvature.py`
- Test: `tests/terrain/test_curvature.py`

**Interfaces:**
- Consumes: `tests.synthetic`.
- Produces: `laplacian_curvature(dem, cellsize) -> np.ndarray`. Positive is concave-up (hollow), negative is convex (mound).

- [ ] **Step 1: Write the failing test**

```python
import numpy as np

from pegmatite_prospector.terrain.curvature import laplacian_curvature
from tests.synthetic import add_mound, add_pit, add_plane, flat


def test_a_plane_has_no_curvature():
    dem = add_plane(flat((50, 50)), cellsize=0.5, dzdx=0.4, dzdy=0.3)
    curv = laplacian_curvature(dem, cellsize=0.5)
    assert np.allclose(curv[5:-5, 5:-5], 0.0, atol=1e-9)


def test_a_pit_centre_is_concave_and_a_mound_centre_is_convex():
    pit = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=6.0, depth=0.6)
    mound = add_mound(flat((100, 100)), 0.5, (50, 50), diameter=6.0, height=0.6)
    assert laplacian_curvature(pit, 0.5)[50, 50] > 0
    assert laplacian_curvature(mound, 0.5)[50, 50] < 0


def test_curvature_of_a_paraboloid_matches_the_analytic_value():
    # z = a * (x^2 + y^2) has Laplacian 4a everywhere.
    a = 0.02
    rows = np.arange(100)[:, None] * 0.5 - 25.0
    cols = np.arange(100)[None, :] * 0.5 - 25.0
    dem = a * (rows**2 + cols**2)
    curv = laplacian_curvature(dem, cellsize=0.5)
    assert np.allclose(curv[10:-10, 10:-10], 4 * a, atol=1e-6)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/terrain/test_curvature.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement**

`pegmatite_prospector/terrain/curvature.py`:

```python
"""Curvature from a DEM."""

import numpy as np


def laplacian_curvature(dem, cellsize):
    """Return the Laplacian of elevation, in inverse metres.

    Positive is concave-up (a hollow collects here), negative is convex (a
    mound sheds). Total curvature only: profile/plan decomposition is not
    split out because nothing downstream distinguishes them yet.
    """
    dz_drow, dz_dcol = np.gradient(dem, cellsize)
    d2z_drow2 = np.gradient(dz_drow, cellsize, axis=0)
    d2z_dcol2 = np.gradient(dz_dcol, cellsize, axis=1)
    return d2z_drow2 + d2z_dcol2
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/terrain/test_curvature.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add pegmatite_prospector/terrain/curvature.py tests/terrain/test_curvature.py
git commit -m "feat(terrain): add Laplacian curvature"
```

---

### Task 5: Hillshade

**Files:**
- Create: `pegmatite_prospector/terrain/hillshade.py`
- Test: `tests/terrain/test_hillshade.py`

**Interfaces:**
- Consumes: `tests.synthetic`.
- Produces: `hillshade(dem, cellsize, azimuth=315.0, altitude=45.0) -> np.ndarray` in 0–1, and `multi_azimuth_hillshade(dem, cellsize, azimuths=(315, 45, 135, 225), altitude=45.0) -> np.ndarray`. Used for visual adjudication of candidates in QGIS at the phase (a) exit gate, not by the detector.

- [ ] **Step 1: Write the failing test**

```python
import numpy as np

from pegmatite_prospector.terrain.hillshade import hillshade, multi_azimuth_hillshade
from tests.synthetic import add_plane, flat


def test_flat_ground_is_uniformly_lit_at_the_sine_of_the_sun_altitude():
    shaded = hillshade(flat((50, 50)), cellsize=0.5, altitude=45.0)
    assert np.allclose(shaded, np.sin(np.radians(45.0)))


def test_a_slope_facing_the_sun_is_brighter_than_one_facing_away():
    lit = hillshade(add_plane(flat((50, 50)), 0.5, dzdx=0.5, dzdy=0.0), 0.5, azimuth=270.0)
    dark = hillshade(add_plane(flat((50, 50)), 0.5, dzdx=-0.5, dzdy=0.0), 0.5, azimuth=270.0)
    assert lit[25, 25] > dark[25, 25]


def test_output_stays_within_zero_and_one():
    dem = add_plane(flat((50, 50)), 0.5, dzdx=3.0, dzdy=3.0)
    shaded = hillshade(dem, 0.5)
    assert shaded.min() >= 0.0
    assert shaded.max() <= 1.0


def test_multi_azimuth_lights_a_slope_that_a_single_azimuth_leaves_dark():
    dem = add_plane(flat((50, 50)), 0.5, dzdx=0.6, dzdy=0.0)
    single = hillshade(dem, 0.5, azimuth=90.0)
    multi = multi_azimuth_hillshade(dem, 0.5)
    assert multi[25, 25] > single[25, 25]
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/terrain/test_hillshade.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement**

`pegmatite_prospector/terrain/hillshade.py`:

```python
"""Hillshade relief rendering."""

import numpy as np


def hillshade(dem, cellsize, azimuth=315.0, altitude=45.0):
    """Return illumination in 0-1 for a light source at the given angles.

    `azimuth` is degrees clockwise from north, `altitude` degrees above the
    horizon. Cast shadows are not modelled; this is local incidence only.
    """
    dz_drow, dz_dcol = np.gradient(dem, cellsize)
    slope_rad = np.arctan(np.hypot(dz_dcol, dz_drow))
    aspect_rad = np.arctan2(dz_drow, -dz_dcol)
    az_rad = np.radians(90.0 - azimuth)
    alt_rad = np.radians(altitude)
    shaded = np.sin(alt_rad) * np.cos(slope_rad) + np.cos(alt_rad) * np.sin(slope_rad) * np.cos(
        az_rad - aspect_rad
    )
    return np.clip(shaded, 0.0, 1.0)


def multi_azimuth_hillshade(dem, cellsize, azimuths=(315.0, 45.0, 135.0, 225.0), altitude=45.0):
    """Mean of hillshades from several directions.

    A single azimuth leaves features aligned with the light invisible, which
    for linear workings such as trenches and adit benches is exactly the wrong
    failure. Averaging directions removes that blind spot at the cost of
    contrast.
    """
    stack = [hillshade(dem, cellsize, az, altitude) for az in azimuths]
    return np.mean(stack, axis=0)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/terrain/test_hillshade.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add pegmatite_prospector/terrain/hillshade.py tests/terrain/test_hillshade.py
git commit -m "feat(terrain): add hillshade and multi-azimuth hillshade"
```

---

### Task 6: Closed-depression extraction

**Files:**
- Create: `pegmatite_prospector/detect/depressions.py`
- Test: `tests/detect/test_depressions.py`

**Interfaces:**
- Consumes: `tests.synthetic`.
- Produces: `fill_depressions(dem) -> np.ndarray` and `depression_depth(dem) -> np.ndarray`. `detect/morphometry.py` consumes the depth array.

- [ ] **Step 1: Write the failing test**

`tests/detect/test_depressions.py` (create `tests/detect/__init__.py`, empty):

```python
import numpy as np

from pegmatite_prospector.detect.depressions import depression_depth, fill_depressions
from tests.synthetic import add_pit, add_plane, flat


def test_ground_without_hollows_has_zero_depression_depth():
    dem = add_plane(flat((100, 100)), cellsize=0.5, dzdx=0.3, dzdy=0.1)
    assert np.allclose(depression_depth(dem), 0.0, atol=1e-9)


def test_depression_depth_recovers_the_pit_depth_at_its_centre():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=4.0, depth=0.6)
    depth = depression_depth(dem)
    assert np.isclose(depth[50, 50], 0.6, atol=1e-6)
    assert np.isclose(depth[50, 20], 0.0, atol=1e-9)


def test_filling_never_lowers_the_surface():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=4.0, depth=0.6)
    assert (fill_depressions(dem) >= dem - 1e-9).all()


def test_a_pit_on_a_slope_is_still_found():
    dem = add_plane(flat((150, 150)), cellsize=0.5, dzdx=0.2, dzdy=0.0)
    dem = add_pit(dem, 0.5, (75, 75), diameter=4.0, depth=0.6)
    # A 4 m pit on a 0.2 gradient drops 0.8 m across its width, so its
    # downhill rim is breached and the retained depth is less than 0.6.
    depth = depression_depth(dem)
    assert 0.05 < depth[75, 75] < 0.6
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/detect/test_depressions.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement**

`pegmatite_prospector/detect/depressions.py`:

```python
"""Closed-depression extraction by fill-difference."""

import numpy as np
from skimage.morphology import reconstruction


def fill_depressions(dem):
    """Return `dem` with every closed depression filled to its spill point.

    Grayscale morphological reconstruction by erosion: the seed is held high
    everywhere except the border, and eroding it down against the DEM leaves
    each hollow filled to the lowest point on its rim.
    """
    seed = np.full_like(dem, dem.max())
    seed[0, :] = dem[0, :]
    seed[-1, :] = dem[-1, :]
    seed[:, 0] = dem[:, 0]
    seed[:, -1] = dem[:, -1]
    return reconstruction(seed, dem, method="erosion")


def depression_depth(dem):
    """Metres of fill required at each cell. Zero outside closed depressions.

    Note the consequence on sloping ground: a pit whose downhill rim is lower
    than its uphill rim retains only the depth below its spill point, so
    measured depth understates excavated depth as gradient rises. That is a
    property of the method, not a bug, and it is why `morphometry` thresholds
    on retained depth rather than assuming true depth.
    """
    return fill_depressions(dem) - dem
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/detect/test_depressions.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add pegmatite_prospector/detect/depressions.py tests/detect
git commit -m "feat(detect): add closed-depression extraction by fill-difference"
```

---

### Task 7: Morphometric filtering

> **Amended during execution.** This task as written below specifies a `circularity`
> field computed as `4*pi*A/P**2` from `skimage` `regionprops.perimeter`, and a
> `min_circularity` threshold. **That metric is wrong at this project's target feature
> size and was replaced during implementation.** Measured at ~9 px, the detected region
> of a 2 m pit at 0.5 m cells: a disc scores 1.767 while a 1-px-wide strip of equal area
> scores **2.308** — the metric inverts, so a `min_circularity` floor preferentially keeps
> linear drainage and rejects round pits. It only behaves as documented at 8+ cells
> across (disc 0.988 vs strip 0.279 at 49 px).
>
> The shipped code uses `elongation` (`axis_minor_length / axis_major_length`, a
> second-moment ratio that is scale-stable: disc 1.0, gully 0.07–0.45, strip 0.0 at every
> size tested) with `min_elongation = 0.4`. Read `elongation`/`min_elongation` wherever
> the text below says `circularity`/`min_circularity`. Tasks 8, 10, and 11 never read the
> field, so no other interface changed.

**Files:**
- Create: `pegmatite_prospector/detect/config.py`
- Create: `pegmatite_prospector/detect/morphometry.py`
- Test: `tests/detect/test_morphometry.py`

**Interfaces:**
- Consumes: `depression_depth` (Task 6), `slope_degrees` (Task 3).
- Produces: `DetectConfig` dataclass; `Depression` dataclass with fields `label`, `centroid_rc`, `area_m2`, `max_depth_m`, `volume_m3`, `equivalent_diameter_m`, `circularity`, `mean_slope_deg`; and `find_depressions(dem, cellsize, config) -> list[Depression]`. `detect/pairing.py` consumes `Depression`.

- [ ] **Step 1: Write the failing test**

```python
import numpy as np

from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.morphometry import find_depressions
from tests.synthetic import add_pit, add_plane, flat, paraboloid_volume


def test_a_prospect_sized_pit_is_detected():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=2.0, depth=0.4)
    found = find_depressions(dem, 0.5, DetectConfig())
    assert len(found) == 1
    assert np.isclose(found[0].max_depth_m, 0.4, atol=1e-6)


def test_a_shallow_dimple_is_rejected():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=2.0, depth=0.1)
    assert find_depressions(dem, 0.5, DetectConfig()) == []


def test_a_pit_far_larger_than_a_hand_dug_working_is_rejected():
    dem = add_pit(flat((300, 300)), 0.5, (150, 150), diameter=60.0, depth=2.0)
    assert find_depressions(dem, 0.5, DetectConfig()) == []


def test_two_separate_pits_are_reported_separately():
    dem = add_pit(flat((150, 150)), 0.5, (40, 40), diameter=3.0, depth=0.5)
    dem = add_pit(dem, 0.5, (110, 110), diameter=3.0, depth=0.5)
    assert len(find_depressions(dem, 0.5, DetectConfig())) == 2


def test_a_circular_pit_scores_high_circularity():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=6.0, depth=0.5)
    assert find_depressions(dem, 0.5, DetectConfig())[0].circularity > 0.7


def test_reported_volume_approximates_the_analytic_volume():
    dem = add_pit(flat((150, 150)), 0.5, (75, 75), diameter=6.0, depth=0.5)
    found = find_depressions(dem, 0.5, DetectConfig())[0]
    expected = paraboloid_volume(diameter=6.0, amplitude=0.5)
    # Cells below the depth threshold are excluded, so measured volume is a
    # slight underestimate.
    assert 0.75 * expected < found.volume_m3 < expected


def test_a_depression_on_ground_too_steep_to_dig_is_rejected():
    # Depth must exceed the plane's drop across the pit radius (1.2 * 2.0 m),
    # or no closed depression forms at all and the test would pass for the
    # wrong reason. The control assertion below pins that down.
    dem = add_plane(flat((150, 150)), cellsize=0.5, dzdx=1.2, dzdy=0.0)
    dem = add_pit(dem, 0.5, (75, 75), diameter=4.0, depth=3.0)
    assert find_depressions(dem, 0.5, DetectConfig(max_slope_deg=35.0)) == []
    # Control: the same depression survives when the slope filter is relaxed,
    # proving the slope filter is what rejected it.
    assert find_depressions(dem, 0.5, DetectConfig(max_slope_deg=80.0)) != []
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/detect/test_morphometry.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement the config**

`pegmatite_prospector/detect/config.py`:

```python
"""Detection thresholds.

Every tunable lives here rather than as a literal in a function body, so that
each calibration revision is a single reviewable diff. Defaults are seeded from
the target description in the design spec -- 1880s hand-dug prospect pits, metre
scale -- and are expected to move during Devil's Head calibration.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DetectConfig:
    # A pit shallower than this is indistinguishable from DTM noise at QL1.
    min_depth_m: float = 0.2
    # Hand-dug workings: below this is a boot scuff, above is a quarry or a
    # natural basin.
    min_diameter_m: float = 1.0
    max_diameter_m: float = 30.0
    # 4*pi*A/P^2. A digital circle scores near 0.9; drainage lines score low.
    min_circularity: float = 0.35
    # Nobody hand-dug a prospect pit on ground steeper than this.
    max_slope_deg: float = 35.0
    # Trend-removal radius handed to `local_relief`.
    smoothing_radius_m: float = 5.0
```

- [ ] **Step 4: Implement morphometry**

`pegmatite_prospector/detect/morphometry.py`:

```python
"""Morphometric filtering of closed depressions."""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from skimage.measure import regionprops

from pegmatite_prospector.detect.depressions import depression_depth
from pegmatite_prospector.terrain.slope import slope_degrees


@dataclass(frozen=True)
class Depression:
    label: int
    centroid_rc: tuple[float, float]
    area_m2: float
    max_depth_m: float
    volume_m3: float
    equivalent_diameter_m: float
    circularity: float
    mean_slope_deg: float


def _circularity(area_px, perimeter_px):
    if perimeter_px <= 0:
        return 0.0
    return float(4.0 * np.pi * area_px / perimeter_px**2)


def find_depressions(dem, cellsize, config):
    """Return depressions passing every morphometric filter in `config`.

    Filters are applied as a conjunction, so a candidate must satisfy all of
    them. Anything rejected here is invisible to every later stage, which is
    why the thresholds are deliberately permissive: pairing in the next task
    is the discriminator, not this.
    """
    depth = depression_depth(dem)
    slope = slope_degrees(dem, cellsize)
    mask = depth > config.min_depth_m
    labels, count = ndimage.label(mask)
    if count == 0:
        return []

    cell_area = cellsize**2
    results = []
    for prop in regionprops(labels):
        area_m2 = prop.area * cell_area
        equivalent_diameter_m = prop.equivalent_diameter_area * cellsize
        if not config.min_diameter_m <= equivalent_diameter_m <= config.max_diameter_m:
            continue
        circ = _circularity(prop.area, prop.perimeter)
        if circ < config.min_circularity:
            continue
        region = labels == prop.label
        mean_slope = float(slope[region].mean())
        if mean_slope > config.max_slope_deg:
            continue
        results.append(
            Depression(
                label=prop.label,
                centroid_rc=(float(prop.centroid[0]), float(prop.centroid[1])),
                area_m2=float(area_m2),
                max_depth_m=float(depth[region].max()),
                volume_m3=float(depth[region].sum() * cell_area),
                equivalent_diameter_m=float(equivalent_diameter_m),
                circularity=circ,
                mean_slope_deg=mean_slope,
            )
        )
    return results
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/detect/test_morphometry.py -v`
Expected: 7 passed

- [ ] **Step 6: Commit**

```bash
git add pegmatite_prospector/detect/config.py pegmatite_prospector/detect/morphometry.py tests/detect/test_morphometry.py
git commit -m "feat(detect): add morphometric filtering of closed depressions"
```

---

### Task 8: Pit–spoil pairing

This is the task the project rests on. If pairing does not discriminate, the candidate list drowns in treefall pits and the phase (a) exit gate cannot be passed.

**Files:**
- Create: `pegmatite_prospector/detect/pairing.py`
- Modify: `pegmatite_prospector/detect/config.py`
- Test: `tests/detect/test_pairing.py`

**Interfaces:**
- Consumes: `Depression` and `find_depressions` (Task 7), `local_relief` (Task 2), `DetectConfig` (Task 7).
- Produces: `Spoil` dataclass with `centroid_rc`, `volume_m3`, `max_height_m`, `distance_m`; and `find_spoil(dem, cellsize, depression, config) -> Spoil | None`. `detect/candidates.py` consumes both.

- [ ] **Step 1: Write the failing test**

```python
import numpy as np

from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.morphometry import find_depressions
from pegmatite_prospector.detect.pairing import find_spoil
from tests.synthetic import add_mound, add_pit, flat


def _dig(dem, cellsize, pit_rc, diameter, depth):
    return add_pit(dem, cellsize, pit_rc, diameter, depth)


def test_a_pit_with_its_spoil_heap_beside_it_is_paired():
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    # Spoil 5 m east, conserving excavated volume.
    dem = add_mound(dem, 0.5, (100, 110), diameter=4.0, height=0.6)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    spoil = find_spoil(dem, 0.5, depression, DetectConfig())
    assert spoil is not None
    assert spoil.distance_m < 8.0


def test_a_lone_depression_is_not_paired():
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is None


def test_a_mound_too_far_away_to_be_this_pit_s_spoil_is_not_paired():
    dem = _dig(flat((300, 300)), 0.5, (150, 150), diameter=4.0, depth=0.6)
    dem = add_mound(dem, 0.5, (150, 250), diameter=4.0, height=0.6)  # 50 m away
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is None


def test_a_mound_far_too_small_to_be_the_displaced_material_is_not_paired():
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=6.0, depth=0.8)
    dem = add_mound(dem, 0.5, (100, 112), diameter=1.5, height=0.1)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is None


def test_bulked_spoil_is_still_paired():
    # Excavated rock heaps up loose, occupying roughly 1.3x its in-situ volume.
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    dem = add_mound(dem, 0.5, (100, 110), diameter=4.6, height=0.66)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is not None


def test_a_treefall_pit_and_its_root_plate_are_paired_and_this_is_a_known_limit():
    # A tipped-up root plate is a mound beside a hollow of conserved volume,
    # geometrically the same signature as a pit and its spoil. Pairing cannot
    # separate them; size and circularity filters and human review must.
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=2.0, depth=0.4)
    dem = add_mound(dem, 0.5, (100, 105), diameter=2.0, height=0.4)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is not None
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/detect/test_pairing.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Add the pairing tunables to the config**

Append these fields to `DetectConfig` in `pegmatite_prospector/detect/config.py`:

```python
    # Spoil sits within this many pit radii of the pit centre. A miner threw
    # material clear of the hole and no further.
    spoil_search_radii: float = 6.0
    # A mound below this height is ground texture, not a heap.
    spoil_min_height_m: float = 0.15
    # Spoil volume divided by excavated volume. Loose rock bulks up, and both
    # measurements are truncated by their thresholds, so the window is wide.
    spoil_min_volume_ratio: float = 0.3
    spoil_max_volume_ratio: float = 4.0
```

- [ ] **Step 4: Implement pairing**

`pegmatite_prospector/detect/pairing.py`:

```python
"""Pit-spoil pairing.

A prospect pit has an adjacent heap of the material taken out of it. Natural
depressions -- boulder hollows, drainage sinks, karst -- generally do not. This
pairing is the main discriminator in the whole detector.

It is not a complete one. A wind-thrown tree leaves a hollow with its root plate
beside it, which is the same geometry at the same scale. Pairing does not
separate those; the size, circularity, and slope filters plus human review at
the exit gate must.
"""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from skimage.measure import regionprops

from pegmatite_prospector.terrain.relief import local_relief


@dataclass(frozen=True)
class Spoil:
    centroid_rc: tuple[float, float]
    volume_m3: float
    max_height_m: float
    distance_m: float


def find_spoil(dem, cellsize, depression, config):
    """Return the mound best explaining `depression` as excavated, or None.

    Search is limited to an annulus around the pit, mounds are extracted from
    the local relief model, and the winner is the closest candidate whose
    volume is consistent with the hole. Volume consistency is the load-bearing
    test: proximity alone would pair a pit with any nearby hummock.
    """
    lrm = local_relief(dem, cellsize, config.smoothing_radius_m)
    pit_radius_m = depression.equivalent_diameter_m / 2.0
    search_m = config.spoil_search_radii * pit_radius_m

    rows = np.arange(dem.shape[0])[:, None]
    cols = np.arange(dem.shape[1])[None, :]
    distance_m = np.hypot(
        (rows - depression.centroid_rc[0]) * cellsize,
        (cols - depression.centroid_rc[1]) * cellsize,
    )

    mound_mask = (lrm > config.spoil_min_height_m) & (distance_m <= search_m)
    labels, count = ndimage.label(mound_mask)
    if count == 0:
        return None

    cell_area = cellsize**2
    best = None
    for prop in regionprops(labels):
        region = labels == prop.label
        volume_m3 = float(lrm[region].sum() * cell_area)
        ratio = volume_m3 / depression.volume_m3 if depression.volume_m3 > 0 else 0.0
        if not config.spoil_min_volume_ratio <= ratio <= config.spoil_max_volume_ratio:
            continue
        centroid = (float(prop.centroid[0]), float(prop.centroid[1]))
        separation = float(
            np.hypot(
                (centroid[0] - depression.centroid_rc[0]) * cellsize,
                (centroid[1] - depression.centroid_rc[1]) * cellsize,
            )
        )
        candidate = Spoil(
            centroid_rc=centroid,
            volume_m3=volume_m3,
            max_height_m=float(lrm[region].max()),
            distance_m=separation,
        )
        if best is None or candidate.distance_m < best.distance_m:
            best = candidate
    return best
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/detect/test_pairing.py -v`
Expected: 6 passed

If the volume-ratio tests fail, the cause is almost certainly that `local_relief` attenuates mound volume through smoothing while `depression_depth` does not attenuate pit volume, biasing the ratio low. Widen `spoil_min_volume_ratio` in the config rather than special-casing anything in the function body, and record the measured bias in the task-9 commit message.

- [ ] **Step 6: Commit**

```bash
git add pegmatite_prospector/detect/pairing.py pegmatite_prospector/detect/config.py tests/detect/test_pairing.py
git commit -m "feat(detect): add pit-spoil pairing"
```

---

### Task 9: Ground-return coverage and detection confidence

**Files:**
- Create: `pegmatite_prospector/detect/coverage.py`
- Test: `tests/detect/test_coverage.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `coverage_confidence(ground_return_counts, cellsize, target_density=4.0) -> np.ndarray` in 0–1, and `blind_spot_mask(confidence, threshold=0.25) -> np.ndarray` of bool. `sources/lidar` will later supply the counts; `detect/candidates.py` consumes the confidence.

The counts array is an input, not something this module computes, which keeps `detect/` free of I/O and makes the whole thing testable without a point cloud.

- [ ] **Step 1: Write the failing test**

```python
import numpy as np

from pegmatite_prospector.detect.coverage import blind_spot_mask, coverage_confidence


def test_dense_returns_give_full_confidence():
    counts = np.full((10, 10), 10.0)
    assert np.allclose(coverage_confidence(counts, cellsize=0.5, target_density=4.0), 1.0)


def test_no_returns_give_zero_confidence():
    counts = np.zeros((10, 10))
    assert np.allclose(coverage_confidence(counts, cellsize=0.5), 0.0)


def test_confidence_scales_with_density_relative_to_target():
    # 0.5 m cells are 0.25 m2, so 1 return per cell is 4 returns per m2.
    counts = np.full((10, 10), 1.0)
    conf = coverage_confidence(counts, cellsize=0.5, target_density=8.0)
    assert np.allclose(conf, 0.5)


def test_blind_spots_are_where_confidence_is_low():
    counts = np.zeros((4, 4))
    counts[0, 0] = 20.0
    mask = blind_spot_mask(coverage_confidence(counts, cellsize=0.5))
    assert not mask[0, 0]
    assert mask[3, 3]


def test_a_negative_result_under_canopy_is_distinguishable_from_open_ground():
    canopy = coverage_confidence(np.zeros((5, 5)), cellsize=0.5)
    open_ground = coverage_confidence(np.full((5, 5), 8.0), cellsize=0.5)
    assert canopy.max() < open_ground.min()
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/detect/test_coverage.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement**

`pegmatite_prospector/detect/coverage.py`:

```python
"""Ground-return density and the confidence of a negative result.

Under dense canopy some cells receive few or no ground returns, and the
detector reports no candidates there. In the output that is indistinguishable
from "no candidates exist there" unless coverage is published alongside. The
map of where we cannot see is nearly as valuable as the candidate list: it is
where a lost working could still be hiding despite the model finding nothing.
"""

import numpy as np


def coverage_confidence(ground_return_counts, cellsize, target_density=4.0):
    """Return 0-1 confidence that a cell was actually observed.

    `ground_return_counts` is ground-classified returns per cell.
    `target_density` is returns per square metre at which detection is
    considered fully reliable; QL1 specifies 8 pulses/m2 aggregate nominal
    pulse density, of which only a fraction reaches the ground under conifer
    canopy, so the default is deliberately below spec.
    """
    density = np.asarray(ground_return_counts, dtype=float) / (cellsize**2)
    return np.clip(density / target_density, 0.0, 1.0)


def blind_spot_mask(confidence, threshold=0.25):
    """True where a negative detection result carries no weight."""
    return np.asarray(confidence) < threshold
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/detect/test_coverage.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add pegmatite_prospector/detect/coverage.py tests/detect/test_coverage.py
git commit -m "feat(detect): add ground-return coverage confidence and blind-spot mask"
```

---

### Task 10: Candidate assembly

**Files:**
- Create: `pegmatite_prospector/detect/candidates.py`
- Test: `tests/detect/test_candidates.py`

**Interfaces:**
- Consumes: `find_depressions` and `Depression` (Task 7), `find_spoil` and `Spoil` (Task 8), `coverage_confidence` (Task 9), `DetectConfig` (Task 7).
- Produces: `Candidate` dataclass with `easting`, `northing`, `depression`, `spoil`, `paired`, `coverage_confidence`; and `find_candidates(dem, cellsize, transform, config, ground_return_counts=None) -> list[Candidate]`. `targets/` will consume this in a later plan.

- [ ] **Step 1: Write the failing test**

```python
import numpy as np
from affine import Affine

from pegmatite_prospector.detect.candidates import find_candidates
from pegmatite_prospector.detect.config import DetectConfig
from tests.synthetic import add_mound, add_pit, flat

# UTM 13N-style transform: origin at 500000, 4350000, 0.5 m cells, north-up.
TRANSFORM = Affine(0.5, 0.0, 500000.0, 0.0, -0.5, 4350000.0)


def test_a_paired_pit_becomes_a_paired_candidate():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    dem = add_mound(dem, 0.5, (100, 110), diameter=4.0, height=0.6)
    candidates = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())
    assert len(candidates) == 1
    assert candidates[0].paired is True
    assert candidates[0].spoil is not None


def test_an_unpaired_depression_is_still_reported_but_flagged_unpaired():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidates = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())
    assert len(candidates) == 1
    assert candidates[0].paired is False
    assert candidates[0].spoil is None


def test_candidates_are_georeferenced_through_the_transform():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert np.isclose(candidate.easting, 500000.0 + 100 * 0.5, atol=1.0)
    assert np.isclose(candidate.northing, 4350000.0 - 100 * 0.5, atol=1.0)


def test_coverage_confidence_is_attached_when_counts_are_supplied():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    counts = np.full(dem.shape, 1.0)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig(), counts)[0]
    assert np.isclose(candidate.coverage_confidence, 1.0)


def test_confidence_is_none_when_no_counts_are_supplied():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert candidate.coverage_confidence is None


def test_featureless_ground_yields_no_candidates():
    assert find_candidates(flat((100, 100)), 0.5, TRANSFORM, DetectConfig()) == []
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/detect/test_candidates.py -v`
Expected: FAIL, `ModuleNotFoundError`

- [ ] **Step 3: Implement**

`pegmatite_prospector/detect/candidates.py`:

```python
"""Assemble depressions, spoil, and coverage into georeferenced candidates."""

from dataclasses import dataclass

from pegmatite_prospector.detect.coverage import coverage_confidence
from pegmatite_prospector.detect.morphometry import Depression, find_depressions
from pegmatite_prospector.detect.pairing import Spoil, find_spoil


@dataclass(frozen=True)
class Candidate:
    easting: float
    northing: float
    depression: Depression
    spoil: Spoil | None
    paired: bool
    coverage_confidence: float | None


def find_candidates(dem, cellsize, transform, config, ground_return_counts=None):
    """Return georeferenced candidates for one DEM window.

    Unpaired depressions are retained rather than dropped. Pairing is strong
    evidence, not a precondition: a spoil heap can be ploughed out, eroded, or
    dumped outside the search annulus, and discarding those silently would hide
    real workings. Ranking uses `paired`; detection does not gate on it.
    """
    confidence = (
        coverage_confidence(ground_return_counts, cellsize)
        if ground_return_counts is not None
        else None
    )

    candidates = []
    for depression in find_depressions(dem, cellsize, config):
        spoil = find_spoil(dem, cellsize, depression, config)
        row, col = depression.centroid_rc
        easting, northing = transform * (col, row)
        cell_confidence = (
            float(confidence[int(round(row)), int(round(col))]) if confidence is not None else None
        )
        candidates.append(
            Candidate(
                easting=float(easting),
                northing=float(northing),
                depression=depression,
                spoil=spoil,
                paired=spoil is not None,
                coverage_confidence=cell_confidence,
            )
        )
    return candidates
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest tests/detect/test_candidates.py -v`
Expected: 6 passed

- [ ] **Step 5: Run the whole suite and lint**

```bash
.venv/bin/python -m pytest -v
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
```

Expected: all tests pass, ruff clean.

- [ ] **Step 6: Commit**

```bash
git add pegmatite_prospector/detect/candidates.py tests/detect/test_candidates.py
git commit -m "feat(detect): assemble georeferenced candidates from depressions, spoil, and coverage"
```

---

### Task 11: Discrimination harness

The tests so far prove each function behaves on inputs built to suit it. This task asks the harder question: on a scene containing both workings and natural features, how much does pairing actually buy?

**Files:**
- Create: `tests/detect/test_discrimination.py`

**Interfaces:**
- Consumes: everything above.
- Produces: no library code. A measurement, and the evidence for or against the project's central assumption.

- [ ] **Step 1: Write the test**

```python
"""Does pairing separate workings from natural depressions on a mixed scene?

Every other test feeds a function input designed to suit it. This one builds a
scene with both populations and measures the separation, because the design
spec names pairing as the single largest technical risk in the project.
"""

import numpy as np
from affine import Affine

from pegmatite_prospector.detect.candidates import find_candidates
from pegmatite_prospector.detect.config import DetectConfig
from tests.synthetic import add_mound, add_noise, add_pit, add_plane, flat

TRANSFORM = Affine(0.5, 0.0, 500000.0, 0.0, -0.5, 4350000.0)
CELLSIZE = 0.5

WORKINGS = [(60, 60), (60, 200), (200, 60), (200, 200), (130, 330)]
NATURAL = [(60, 330), (200, 330), (330, 60), (330, 200), (330, 330), (130, 130)]


def _scene(noise_sigma=0.0):
    # Gradient is deliberately gentle. On steeper ground a 3 m pit 0.5 m deep
    # spills downhill and its retained depth falls below `min_depth`, which
    # would make this a test of depression retention rather than of pairing.
    dem = add_plane(flat((400, 400)), CELLSIZE, dzdx=0.08, dzdy=0.04)
    for rc in WORKINGS:
        dem = add_pit(dem, CELLSIZE, rc, diameter=3.0, depth=0.5)
        # 6 m offset: inside the pairing search annulus, clear of the pit rim.
        dem = add_mound(dem, CELLSIZE, (rc[0], rc[1] + 12), diameter=3.2, height=0.52)
    for rc in NATURAL:
        dem = add_pit(dem, CELLSIZE, rc, diameter=3.0, depth=0.5)
    if noise_sigma:
        dem = add_noise(dem, noise_sigma, seed=20260727)
    return dem


def _nearest_truth(candidate, truth_rcs):
    best = min(
        truth_rcs,
        key=lambda rc: np.hypot(
            candidate.depression.centroid_rc[0] - rc[0],
            candidate.depression.centroid_rc[1] - rc[1],
        ),
    )
    return np.hypot(
        candidate.depression.centroid_rc[0] - best[0],
        candidate.depression.centroid_rc[1] - best[1],
    )


def test_every_planted_depression_is_detected():
    candidates = find_candidates(_scene(), CELLSIZE, TRANSFORM, DetectConfig())
    assert len(candidates) >= len(WORKINGS) + len(NATURAL)


def test_pairing_separates_workings_from_natural_depressions():
    candidates = find_candidates(_scene(), CELLSIZE, TRANSFORM, DetectConfig())
    paired_are_workings = 0
    paired_are_natural = 0
    for candidate in candidates:
        to_working = _nearest_truth(candidate, WORKINGS)
        to_natural = _nearest_truth(candidate, NATURAL)
        if candidate.paired:
            if to_working < to_natural:
                paired_are_workings += 1
            else:
                paired_are_natural += 1
    # Recall on workings, and no natural depression paired.
    assert paired_are_workings == len(WORKINGS)
    assert paired_are_natural == 0


def test_pairing_survives_realistic_dtm_noise():
    # 5 cm is roughly the tested vertical accuracy of the D23 acquisition.
    candidates = find_candidates(_scene(noise_sigma=0.05), CELLSIZE, TRANSFORM, DetectConfig())
    paired = [c for c in candidates if c.paired]
    recalled = sum(1 for c in paired if _nearest_truth(c, WORKINGS) < _nearest_truth(c, NATURAL))
    assert recalled >= 4  # 5 planted workings; one may be lost to noise
```

- [ ] **Step 2: Run it**

Run: `.venv/bin/python -m pytest tests/detect/test_discrimination.py -v`

This test is expected to require tuning before it passes. That is the point of the task — it is the first honest measurement of whether the detector's core assumption holds. Adjust values in `DetectConfig` only. If it cannot be made to pass by tuning config, **stop and report**: the design's central premise needs revisiting, and that is a finding, not a failure of this plan.

- [ ] **Step 3: Commit**

```bash
git add tests/detect/test_discrimination.py pegmatite_prospector/detect/config.py
git commit -m "test(detect): add mixed-scene discrimination harness"
```

- [ ] **Step 4: Record the outcome**

Append a short section to `docs/roadmap.md` under "Method improvements" recording the measured separation, the config values it required, and any natural-feature class that defeated pairing. This is the evidence the phase (a) exit gate will be argued from.

---

## What this plan does not build

Recorded so the omissions stay visible rather than becoming assumptions:

- **Openness, sky-view factor, VAT, TPI.** The spec lists them under `terrain/`, but the rule-based detector consumes none of them, and roadmap M2 calls for choosing visualizations by measuring recovery of known workings rather than by preference. Building them before that comparison exists is guessing. Add to the roadmap as deferred, triggered by M2.
- **Profile and plan curvature separately.** Total curvature only, until something downstream distinguishes them.
- **Multi-scale and shape-aware detection.** Roadmap C4 already holds this; pits are circular, trenches linear, adits notch a slope, and one scale with a single shape filter finds only the first. Triggered by false-positive review showing shape confusion.
- **A shape metric validated across the full 1–30 m size range.** The axis-ratio elongation that replaced circularity (see the amendment on Task 7) was checked against discs, 1-px strips, and 2-px gullies from 5 to 197 px and is scale-stable across that span, which is enough for this plan. It has not been checked against the shapes that actually generate false positives — treefall hollows, boulder gaps, and slope-parallel benches. That validation belongs with real DEM data, not synthetic geometry.
- **Any I/O.** No tile discovery, no LAZ download, no PDAL, no GeoTIFF writing, no register. Those are the next two plans.
- **Real-data validation.** Every test here is synthetic. Passing this plan proves the detector works on geometry we invented, which is necessary and not sufficient. The Devil's Head recall check comes with `sources/lidar`.
