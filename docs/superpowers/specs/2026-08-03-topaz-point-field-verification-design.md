# Topaz Point field verification — design

**Status:** approved
**Date:** 2026-08-03
**Supersedes nothing.** Narrows the phase (a) plan in
[2026-07-27-pegmatite-prospector-design.md](2026-07-27-pegmatite-prospector-design.md) to one
walkable corridor, and consumes the land-status design in
[2026-07-27-land-status-design.md](2026-07-27-land-status-design.md).

## Why this exists

`terrain/` and `detect/` are complete and provably recover pit–spoil pairs from synthetic DEMs. They
have never touched a real elevation measurement, and no layer above them can read a file or open a
socket. This design is the shortest honest route from that state to a person standing on ground the
detector nominated, holding a claim specific enough to be wrong.

The goal is **not** to relocate the lost 1880s pocket. It is to find out whether the detector works
on real terrain, at a cost that fits one field trip.

## Goal and success criteria

One corridor of Rampart Range Road, processed end to end at 0.5 m from raw point cloud, producing
coordinates that each carry a falsifiable prediction of what is on the ground.

The trip succeeds if it yields **both**:

- **Specificity** — of the candidates flagged inside a surveyed strip, what fraction are genuine
  workings.
- **Recall** — of the workings actually present in that strip, what fraction the detector flagged.

Both numbers come from the same walk. Neither is a pass/fail threshold; see "The gate stays human".

## Scope

**In:** `sources/`, DTM generation and a bounded filter experiment, detection over the corridor,
`landstatus/` attribution, `targets/` register, and a new `fieldkit/` export. Roadmap **C13** and
**M3** (in a reduced form), and **G3** strengthened.

**Out, and recorded so the omissions stay visible:**

| Deferred | Why it is safe to defer here | Trigger |
| --- | --- | --- |
| `evidence/`, `rank/` | This trip tests the detector, not the prospectivity model. Over 9 km² ranking by detection quality suffices. | Before phase (b) output is trusted |
| G2 novelty term | Every evidence layer rewards proximity to known localities. Correct for calibration, wrong for the goal. | Before phase (b) is taken seriously |
| G5 overlap buffer | **Its failure mode cannot occur.** The corridor loads as a single window, so no pit's spoil can fall outside the loaded array. | Before any tiled run |
| M3 in full (georeferencing historical quads) | Would yield few labels at ±12–40 m against a 2 m target. Transects produce better ground truth for less work. | If transects prove insufficient |
| M4 in full (track auto-matching) | A minimal GPX round trip is built; full track matching is not. | When trip cadence makes it worth it |
| M2, M5, C1–C12 | Unchanged from the roadmap. | Unchanged |

**C13 is explicitly NOT deferred.** See "Performance is a scope decision here".

## The AOI is derived, never hardcoded

Anchor: **Topaz Point Picnic Area, 39.2577683 N, −105.1191561 W, 8,809 ft** (a.k.a. Virgins Bath
Picnic Ground), on the Devils Head 7.5′ quad.

1. Fetch the **FSR 300** (Rampart Range Road) centreline from the USFS road service.
2. Take the centreline within **±3 km along-road** of the anchor.
3. Buffer **400 m** each side — roughly a ten-minute walk-in on this terrain.
4. Intersect the buffer with the LPC tile grid and snap to whole tiles.
5. **Report tile count and total bytes, and stop until a human approves.**

Step 5 is a hard gate, per [ADR 0001](../../decisions/0001-stream-rather-than-store.md). This
project can generate a terabyte by accident.

Measured sizings, from real road geometry:

| Corridor | Extent | Area | Tiles | Size |
| --- | --- | --- | --- | --- |
| ±1 km, 400 m | 1.0 × 2.6 km | 2.6 km² | 8 | ~1.02 GB |
| ±2 km, 400 m | 1.4 × 3.6 km | 5.0 km² | 8 | ~1.02 GB |
| **±3 km, 400 m** | **2.0 × 4.6 km** | **9.3 km²** | **18** | **~2.31 GB** |

Sizes are the tile count against the **~128 MB** a real D23 LPC tile averages, measured from TNM
discovery. An earlier revision of this table assumed 75 MB/tile and understated every row by ~70%.

±3 km is chosen. Download is not the constraint — ~2.31 GB against 163 GB free. The constraint is how
much ground a person can search, so the extra reach buys somewhere better to *place* transects
rather than more walking.

**Why a road buffer rather than a bounding box.** A box of equal reach downloads far more tile and
puts half its candidates an hour's bushwhack from the vehicle. The buffer makes reachability
structural instead of something sorted for afterwards. This is roadmap **C9** in its cheap form.

## `sources/`

One adapter per source. Nothing above this layer knows HTTP exists.

| Module | Endpoint | Source CRS |
| --- | --- | --- |
| `tnm.py` | `tnmaccess.nationalmap.gov/api/v1/products` | EPSG:4326 |
| `dem.py` | `prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/...` via `/vsicurl` | **EPSG:26913** |
| `lidar.py` | `rockyweb.usgs.gov/vdelivery/.../LAZ/*.laz`, then PDAL | EPSG:6342 / EPSG:5703, GEOID18 — *unverified* |
| `roads.py` | `apps.fs.usda.gov/arcx/rest/services/EDW/EDW_RoadBasic_01/MapServer/0/query` | EPSG:4326 |
| `usmin.py` | `mrdata.usgs.gov/services/usmin`, WFS, `typeName=points-high` | **EPSG:4267 (NAD27)** |
| `landstatus.py` | USFS `EDW_SurfaceOwnership_01`, `EDW_BasicOwnership_01`, `EDW_ForestSystemBoundaries_01`; BLM `Cadastral/BLM_Natl_PLSS_CadNSDI` | EPSG:4326 |

Two notes on that table, both learned the hard way:

- **`dem.py` reads EPSG:26913, not 6342.** Verified by reading tile headers: every delivered
  `CO_ArapahoRooseveltPikeNF_D23` 1 m tile declares NAD83 / UTM 13N (the 1986 realization), not the
  NAD83(2011) realization the point-cloud metadata declares. Asserting 6342 made every windowed read
  of the delivered product raise. With no NADCON5 grids installed pyproj treats the two as
  numerically identical — measured 0.000 m at Topaz Point — so nothing is resampled, but the boundary
  assertion names what the service actually sends.
- **The `lidar.py` row describes the point cloud and is unverified.** It comes from the acquisition
  metadata, not from a LAZ header this project has read. Plan 2 reads one and settles it. This spec
  was already wrong once about a CRS, in the row directly above.

### Four invariants, each earned by an observed failure

These are not defensive programming in the abstract. Every one of them is a mistake that actually
happened while designing this document.

**1. Assert the CRS at the boundary; reproject explicitly.** USMIN publishes **NAD27** while the
lidar is **NAD83(2011)**. In Colorado that datum shift is tens of metres — enough that a "recall
hit" on a 2 m pit would be coincidence. Every adapter declares its source CRS, asserts it against
what the response actually carries, and converts to EPSG:6342 at the boundary.

**2. An empty response is not an empty area.** TNM returned **HTTP 200, no error field, zero items**
for a bbox that had returned 160 tiles twenty minutes earlier; three retries also came back empty.
Reading that as "no tiles here" would skip real ground while reporting clean coverage. `tnm.py`
distinguishes *the service said zero* from *the service failed*, retries with backoff, and raises
rather than returning an empty list it cannot vouch for.

**3. Never trust a server-side spatial filter without verifying it filtered.**
`mrdata.usgs.gov/mrds/mrds.json?bbox=…` **silently ignores the bbox** and served 697 MB of the entire
national dataset. Every adapter that passes a bbox checks the response against it — but *containment*
is the wrong check for line geometry, and the two adapters differ accordingly:

- `roads.py` asserts only that **the filter was applied**, within a **1° overhang allowance**. The
  query uses `esriSpatialRelIntersects`, so a road crossing the boundary is returned *in full* and its
  far vertices are legitimately outside the box. Measured on a real 0.5° query: 967 of 24,980 vertices
  outside, across 10 straddling features; largest overhang 0.021°. An ignored filter has a different
  signature — a continental extent, not a road's length of overhang.
- `usmin.py` uses **near-containment**, within a 0.01° allowance for the WGS84/NAD27 difference in how
  the caller states the box and the service applies it. A point has no extent and cannot straddle a
  boundary, so the stricter check is available there and is used.

**4. Assert expected fields are present and non-null.** The USFS road service returned ten features
with every `NAME` null, because its fields are **lowercase**. USMIN rejects `typeName=points`; it
requires `points-high`. Both failed *just enough to look like data*.

### Tile selection is arithmetic, not an API call

The LPC grid is **1 km on UTM 13N**, verified against tile `48604345` = easting 486 km / northing
4345 km. The corridor's tile set is therefore computed geometrically, and TNM is used only to resolve
download URLs. A TNM outage cannot silently shrink the AOI.

### Parsing notes worth not rediscovering

- USMIN WFS GML coordinates are `lon,lat` pairs, space-separated. Each `featureMember` carries a
  `boundedBy` pair *before* its point, so take the last single-pair `<gml:coordinates>` element.
- USFS road fields are lowercase: `name`, `id`, `surface_type`, `oper_maint_level`, `loc_error`,
  `gis_miles`, `route_status`.
- `mindat.org`, `mapcarta.com`, and `mrdata.usgs.gov/usmin/` all return 403 to automated fetches.
  `curl` against the WFS endpoint works.

## The DTM, and how we know it is good enough

### The problem

Roadmap **M6** measured specificity as perfect at σ = 0.05 m and **gone** by σ = 0.10 m. The 3DEP D23
acquisition's *tested* vertical accuracy is RMSEz **5.48 cm** (point cloud) / **5.54 cm** (DEM) — on
open ground, before this project reclassifies under canopy. We are operating within a couple of
centimetres of a cliff, with no ground truth in the corridor to measure against.

### SMRF parameters, and the hazard in the defaults

From `pdal --options filters.smrf` on the installed PDAL 2.10.2:

| Option | Default | Relevance |
| --- | --- | --- |
| `cell` | **1.0 m** | Too coarse. A 2 m pit is ~4 cells across at 1 m. |
| `threshold` | **0.5 m** | Elevation tolerance for accepting ground. Target pits are **0.2–0.6 m deep** — the tolerance is the magnitude of the signal. |
| `window` | derived | If the morphological window spans the pit, the pit stops being a pit. |
| `slope` | 0.15 | Interacts with `threshold` on graded ground. |
| `scalar` | 1.25 | Scales threshold by slope. |
| `returns` | `last, only` | Correct as-is for ground under canopy. |

`threshold = 0.5` against `min_depth_m = 0.2` is the specific, nameable form of the project's
standing warning that standard ground filters smooth away the depressions being hunted.

The *direction* of that risk is not obvious from theory: SMRF's morphological opening removes bumps
and tends to preserve hollows, so the greater danger is the threshold test rejecting genuine returns
at a pit floor, plus interpolation across sparse returns inside a small pit. This is why it is an
experiment and not a guess.

### The bounded experiment

Not the full M1 sweep. **Five DTMs** over one corridor: three SMRF configurations plus
**`filters.pmf`** and **`filters.csf`** as cross-checks. Roadmap M1 asks for a comparison rather than
a favourite, and both alternatives are installed.

The three SMRF configurations, with concrete starting values so the experiment is reproducible rather
than a matter of taste:

| Config | `cell` | `threshold` | `window` | `slope` | `scalar` |
| --- | --- | --- | --- | --- | --- |
| `smrf-default` | 1.0 | 0.5 | derived | 0.15 | 1.25 |
| `smrf-mid` | 0.5 | 0.3 | 12 | 0.15 | 1.25 |
| `smrf-micro` | 0.5 | 0.15 | 6 | 0.20 | 1.0 |

`smrf-micro` sets `threshold` **below** `min_depth_m` (0.15 against 0.20) so the ground tolerance can
no longer swallow the shallowest target. `smrf-default` is included precisely to quantify how much is
lost by not thinking about it — if it wins, that is a finding too. These are starting points; if the
winner sits at an edge of the table the table gets extended rather than the winner declared.

### Measuring our own noise floor with no ground truth

Two methods, both computable from data already in hand, requiring no extra download.

**1. Road-surface planarity.** FSR 300 is crushed aggregate, graded, unvegetated, and runs through
the AOI. Fit local planes to DTM cells on the road surface and take the residual scatter. This is an
empirical, site-specific, canopy-free noise floor, directly comparable to the σ column in M6's table.

**2. Half-split repeatability — the load-bearing one.** Split ground returns into two disjoint
halves, build two independent DTMs, difference them, take σ/√2 per neighbourhood. This asks the
question that actually governs detector behaviour: *would this bump still be here if we had sampled
differently?* It works under canopy, where method 1 cannot go, and it targets false microtopography —
the thing that generates spurious pit–spoil pairs.

**Stated limit:** method 2 measures sampling and interpolation repeatability, not absolute accuracy;
two halves share systematic biases. But false microtopography *is* what breaks specificity, so this
is the right proxy — arguably better than absolute RMSEz for this purpose.

### This strengthens G3

`detect/coverage.py` currently infers visibility from ground-return **density**, a proxy. Measured
local noise is the direct measurement. The per-cell noise raster therefore composes with — and partly
supersedes — coverage confidence, and every candidate carries the measured DTM noise at its own
location. A candidate in a 12 cm-noise cell is flagged as such rather than ranked silently beside a
4 cm one.

### Acceptance criterion, fixed before looking at the answer

**Criterion:** median half-split σ over the corridor's *canopied* ground must be **≤ 0.06 m**, and the
map of where it is not gets published.

**"Canopied" is defined operationally**, not by eye: cells whose ground-return density falls below
`coverage_target_density` (4.0 returns/m², already a committed config value deliberately set below the
QL1 8 pulses/m² aggregate spec precisely because canopy intercepts most of it). Reporting the median
over *all* ground would let open road and meadow mask the canopy that actually threatens the result.

**Where 0.06 m comes from, stated honestly.** It is an interpolation, not a measured point. M6
measured σ = 0.05 m (0 false pairings / 360 trials, mean recall 4.05/5) and σ = 0.08 m (5 / 120, mean
recall 2.85/5). 0.06 m sits between a row that is bulletproof and a row that is already degrading, and
is chosen as the nearest round figure that stays on the good side without demanding better than the
delivered product's own tested 5.48 cm. It is a judgment call about where to stop, not a threshold the
data hands us — and it deliberately is *not* a pass/fail gate on the project, only on whether this
trip is called verification or reconnaissance.

If no configuration reaches it, the correct response is **not** to relax detector thresholds until
candidates appear. It is to record that the M6 specificity result does not transfer to this site, and
that the trip becomes reconnaissance.

### Outputs

One 0.5 m DTM (winning configuration), a per-cell noise raster, the ground-return coverage raster,
and a written record of what each of the five configurations scored. "We ran SMRF" is not a result.

## Detection over the corridor

### One window, not a tiling

4,000 × 9,200 cells at 0.5 m ≈ 36.8 M cells, ~294 MB per float64 array — it loads whole. Processing
as a single window is what makes deferring **G5** principled rather than convenient: the
overlap-buffer failure mode (a pit detected but silently unpaired because its spoil fell outside the
window) *cannot occur* when there is only one window.

### Performance is a scope decision here

That choice has a cost. `find_spoil` recomputes a full-array `local_relief` per candidate. **C13**
measured 0.12 s per call on a 2,000 × 2,000 tile; this array is 9.2× larger, so ≈1.1 s per call. At
the 81 candidates/km² C13 observed, 9.3 km² gives ~750 candidates ≈ **14 minutes** — and C13 warns
real terrain will exceed that density. At 3× density it is ~40 minutes per run, across five DTM
configurations.

**C13 therefore comes into scope.** The fix is small and provably behaviour-neutral: compute the
relief model once per window and pass it in; the roadmap already records that the recomputed array is
identical on every call.

### Detector configuration is unchanged

`min_depth_m` 0.2, `min_diameter_m` 1.0, `max_diameter_m` 30.0, `spoil_search_radii` 9.0, and the
rest as committed. These are expected to move during calibration — but they move **in response to
field outcomes, never in anticipation of them.** Tuning thresholds pre-trip to produce a candidate
count that feels right is how noise gets fitted.

## Land status attributes; it never masks

At phase (a), `landstatus/` runs **after** detection. A working inside closed ground is calibration
ground truth: a closed target the detector correctly found is a *success*, and masking beforehand
would delete the evidence. Only at phase (b) does closed geometry additionally prune the tiling grid.

`collect_status` precedence is unchanged from the G1 spec: `closed` > `permission_required` > `open`.
Absence of coverage yields `unknown`, never `open`. The default fails safe.

### Verified at the anchor

`EDW_SurfaceOwnership_01/0` at 39.2577683, −105.1191561 returns `ownerclassification = USDA FOREST
SERVICE`, `status = Reserved Public Domain`, `nfslandunitname = Pike National Forest`, reserved
**1892** under the Creative Act. That classifies `open`.

`BLM_Natl_PLSS_CadNSDI/MapServer/3` at the same point returns **T9S R69W, Section 21, aliquot
`NENW`**, `PLSSID CO060090S0690W0` — the granularity BLM geocodes claims to.

### What the PSICC policy actually says

From *Rockhounding, Prospecting, and Fossil Hunting on the PSICC*, June 2019 — the document `open` is
defined by reference to:

- Excluded even for non-commercial activity: **Wilderness**, **Wild and Scenic River corridors**,
  **historical or archaeological sites**, **campgrounds**, **administrative sites**, and areas
  **withdrawn from mineral entry**.
- Rockhounding is "the searching and collection of **small quantities** of common variety rocks,
  gems, or other geologic materials for **personal use**", and must not cause "significant surface
  disturbance".
- A Notice of Intent is required to use explosives, use power equipment for excavation, drive
  vehicles off public roads or trails, or clear vegetation.
- Excavations must be refilled and revegetated, "no matter how small".

**There is no published poundage for this forest.** The widely repeated 25 lb/day and 250 lb/year
figures are a **BLM** rule and do not apply to National Forest land. The authoritative answer requires
a call to the **South Platte Ranger District, (303) 275-5610**.

Two consequences for this corridor:

- **Devil's Head Lookout is closed on two counts** — NRHP-listed (2003) *and* a staffed
  administrative site. Devils Head campground is closed as a campground.
- **The picnic ground the AOI is named after may itself be excluded.** Topaz Point is a developed
  recreation site; the exclusion list names campgrounds, not picnic grounds, but a ranger could
  reasonably read it across. This is an argument for the corridor rather than the site, which is the
  AOI already chosen.

There is an irony worth stating plainly: this project exists to find historical workings, and
historical sites are closed to collecting. A target can be an excellent *detection* result and a
closed *collecting* result simultaneously. `collect_status` models exactly that.

### Claims flag, never mask

BLM publishes no GIS service for mining claims — not under `admin_boundaries`, `lands`, or
`Cadastral`. Claims exist as tabular records at `reports.blm.gov/reports/MLRS`, keyed to PLSS. This
confirms concession **C12**: claims apply at ~160-acre aliquot resolution as a flag, never a mask.
The MLRS retrieval route remains an open research task rather than a solved adapter.

## Ground truth, and why it comes from the walk

**USMIN is empty where the corridor is.** Measured from the anchor:

| Radius | USMIN features | Character |
| --- | --- | --- |
| ≤ 5 km | **0** | — |
| ≤ 8 km | 6 | Open pit mines; nearest 5.39 km, Dakan Mountain quad |
| ≤ 12 km | 17 | Mostly quarries and open pits |
| ≤ 20 km | 61 | Only **9** typed "Prospect Pit" in the whole 55 × 44 km box |

Partly expected — USMIN digitises what got *mapped*, and 1880s hand-dug pits are what did not. But it
means recall cannot be scored against a list here, for two independent reasons: a USMIN point is a
**±12–40 m circle** (1:24,000 map accuracy plus the NAD27 offset) against a 2 m target, and the
features that do exist are **the wrong size class** — a hundred-metre quarry has no pit-and-adjacent-
spoil signature to exercise the discriminator.

### The desk-only sanity check, run first and cheaply

Before any download or PDAL work, run the existing detector over the **11 USMIN features on the
Dakan Mountain and Devils Head quads** returned by the implemented search box (the nearest 5.4–7.3 km
from the anchor), using the delivered 1 m DEM streamed over `/vsicurl`. No download, no point cloud,
no ground reclassification.

**What it can establish:** whether the pipeline runs end to end — network, CRS assertions, windowed
`/vsicurl` reads, detector — against real data, before spending a day on toolchain and tiles. If
*every* mapped feature comes back silent, something is broken, and that is worth knowing cheaply.

**What it cannot establish:** anything about recall, in either direction. **Neither a hit nor a miss
at these features is informative on its own.** A hit is not evidence the detector works: the features
are the wrong size class, the delivered DEM uses the ground classification this project rejected, and
USMIN positions are ±12–40 m, so a candidate near a mapped point may be unrelated to it. A miss is
not evidence the detector is broken either: `DetectConfig.max_diameter_m` is **30 m**, so a 100 m
open-pit mine is rejected **by design**, and zero candidates at such a feature is correct behaviour.

The signal is the **aggregate, not the row**. Most features hitting means nothing is obviously
broken; *all* of them silent means something is; a few scattered `NO DETECTION` rows mean neither.
A reader who sees a sheet of `NO DETECTION` rows against hundred-metre quarries must not read it as
"stop" — it is what the committed thresholds are supposed to do. This is still weaker than the
asymmetry the parent spec states for the exit gate (*can demonstrate the detector is broken; cannot
demonstrate it is good*), because here even the negative direction only fires on a total blackout.

This is roadmap **C2** (reconnaissance on the delivered DEM before re-processing point cloud for
top-ranked ground) pulled earlier than its stated trigger, and used only where its known weakness is
irrelevant.

### Survey transects

Topaz Point is a known collecting locality worked for 140 years. The ground truth is not in a
database; it is underfoot.

**3–4 strips totalling 5–10 hectares** — a realistic day of careful searching in conifer forest. A
working default is **250 m × 100 m = 2.5 ha per strip**, long axis oriented along the contour so that
sweeps are walked level rather than up and down, and 100 m wide so that four passes at ~12 m spacing
cover it with overlapping visual range. Strips are rectangles in EPSG:6342 and ship as their own
GeoPackage layer plus GPX track, so the boundary is navigable in the field — an unwalked corner
invalidates the recall figure for that strip.

Each strip gets its full candidate list *and* a blank recording sheet. The whole strip is walked. This
yields three things a pin-hopping walk cannot:

- **Specificity** — flagged points that turn out to be treefall hollows or boulder gaps.
- **Recall** — workings found on ground the detector had no opinion about. *Only exhaustive coverage
  can measure this.*
- **Negatives** — which roadmap **C3** identifies as the hard half to obtain, and which this
  generates for free.

Waypoints outside the strips still ship, but they are extra, not the experiment.

**Placement criteria:** candidate density, `collect_status = open`, walk-in from FSR 300, measured DTM
noise low enough that a null result is interpretable, and ground walkable enough to search.

**One strip must sit on low candidate density**, matched on slope band, canopy, and measured noise.
Placing every strip where the detector is confident would measure recall only on easy ground, making
a systematic blind spot invisible by construction. If that strip yields many misses, that is a more
valuable finding than another confirmed hit.

## The field kit

### Three artifacts

**`targets.gpkg`** — EPSG:6342. Layers: `candidates`, `transects`, `low_confidence_extent`,
`field_observations`.

**`field.gpx`** — the GPX specification **mandates WGS84**, while the register is NAD83(2011). In
CONUS those differ by 1–2 m: below the ±5 m GPS noise, but not below the 2 m target size. The
exporter **reprojects 6342 → 4326 explicitly and asserts it** rather than relabelling. Waypoint
`<name>` stays short (`TP-014`) because Garmin units truncate hard; the prediction goes in `<desc>`.

**`field-cards.html`** with a print stylesheet — one card per half-page. Paper and a pencil, and
photograph everything, since photos are the cheapest high-value field data available.

### The prediction is composed from detector output, not invented

| Card line | Source |
| --- | --- |
| pit ~2.4 m across | `Depression.equivalent_diameter_m` |
| ~0.35 m deep | `Depression.max_depth_m` |
| spoil ~0.5 m high, ~6 m NE | `Spoil.max_height_m`, `Spoil.distance_m`, bearing from `spoil_easting/northing` |
| ground slope 12° | `Depression.mean_slope_deg` |
| confidence 0.81 | `coverage_confidence` + measured local DTM noise |
| volume ratio 2.9 | `Spoil.volume_m3 / Depression.volume_m3` |

### The find aid

Phone GPS is roughly **±5 m** under conifer canopy against a **2 m** target — a bare coordinate can
put you on top of the thing without knowing it. Each card therefore carries a local find aid, derived
in preference order from: distance and bearing to the nearest point on the FSR 300 centreline; the
candidate's own **spoil heap**, often the larger and more visible signal; and the nearest DEM-derived
drainage line.

### Ranking, and what it is not

Ranked on **detection quality alone** — paired before unpaired, then volume-ratio plausibility, then
coverage confidence, then low measured noise. Explicitly **not** prospectivity: `evidence/` and
`rank/` are deferred, and presenting detection confidence as a geological score would misrepresent
it.

## The data model must be able to represent a miss

This is the requirement most easily lost, and losing it would silently void the recall measurement.

Recall depends on recording workings the detector **never flagged**. Those have no candidate to
adjudicate. So the register cannot be merely a set of desk candidates awaiting verdicts.

`field_observations` therefore carries an **`origin`** field (`desk` | `field`). A working found on a
transect that was never a candidate becomes a new record with `origin = field`,
`status = field-confirmed`, and a null candidate link. **Without this, a recall miss is literally
unrepresentable, and the experiment would discard the measurement it was designed to obtain.**

The transect recording sheet is a separate artifact from the cards for the same reason: it needs blank
rows for things nobody predicted, each with a GPS reading, size, depth, whether spoil was present and
on which side, and a photo number.

### Position provenance

A GPS-recorded field position carries the same ±5 m. So `position_source` (`gps` | `dem`) and an
accuracy estimate are stored per record. Comparing a ±5 m field fix against a ±0.5 m DEM candidate is
fine for *matching*; treating them as equally precise later would quietly corrupt anything fitted to
them — roadmap **C1** and **C3**.

### The round trip

Build the **minimal** version of roadmap **M4**: read the GPX back off the phone, match waypoints to
candidates by the `TP-###` in the name and by proximity, create `origin = field` records for
unmatched waypoints, and take tick-box results from a transcription of the cards. Full track-based
auto-matching stays M4.

The argument for building even this much now is M4's own: the feedback loop only compounds if it is
frictionless. A trip whose results never get entered produced nothing.

## The gate stays human

The phase (a) exit gate remains **a human judgment call, not a numeric threshold**, unchanged from
the parent spec. With a ground-truth set this small, a recall figure can demonstrate the detector is
broken but cannot demonstrate it is good. Any threshold set here would be false precision. **No
automated pass/fail check is to be added.**

What changes is that the transects make the numbers *mean* something they could not have meant
against USMIN — they are measured on the right size class, at the right place, with no datum error
and no 1:24,000 accuracy ceiling.

## Implementation decomposition

**This design is too large for a single implementation plan**, and saying so here is cheaper than
discovering it at task 14. It covers six adapters, a five-configuration DTM experiment, a performance
refactor, a detection run, a land-status module, a persistent register, and a field-export module.
Written as one plan it would be unreviewable and its later tasks would be planned against assumptions
the earlier ones had already invalidated.

It decomposes along a natural seam — each piece ends at a point where something real can be looked at:

**Plan 1 — `sources/` and the corridor.** Four of the adapters — `tnm`, `roads`, `usmin`, `dem` —
plus `crs` and `http`, with their invariants; corridor derivation from FSR 300, arithmetic tile
selection, the download gate, and **the free sanity check**: run the existing detector over the 11
mapped features on the Dakan Mountain and Devils Head quads using the delivered 1 m DEM over
`/vsicurl`. No PDAL, no download. `lidar.py` needs PDAL and belongs with Plan 2; `landstatus.py`
attributes targets and belongs with Plan 3.
*Ends with:* a decision about whether the pipeline runs end to end on real data. Per the sanity-check
section above, individual hits and misses at these features are both uninformative — a 100 m open pit
is outside `max_diameter_m` and is *supposed* to be rejected. Only a total blackout across every
feature signals breakage, and that is what this catches before any of the expensive work starts.

**Plan 2 — the DTM.** PDAL SMRF at 0.5 m, the five-configuration experiment, both noise-floor
measurements, the per-cell noise raster, and **C13**.
*Ends with:* a number compared against the 0.06 m criterion, and therefore a decision about whether
this trip is verification or reconnaissance. This is the gate on everything downstream.

**Plan 3 — detection, land status, register, field kit.** The corridor run, `collect_status`
attribution, `targets.gpkg`, transect placement, the three field artifacts, and the minimal GPX round
trip.
*Ends with:* files on a phone and paper in a pocket.

Plan 2 is deliberately gated behind Plan 1's sanity check, and Plan 3 behind Plan 2's criterion. Each
plan gets its own `writing-plans` pass. **Plan 1 is the one to write first**, and nothing in Plans 2
or 3 should be planned in detail until Plan 1 has run — its results change what they should contain.

## Testing posture

Unchanged in principle from the project standard, with additions:

- `terrain/` and `detect/` keep TDD against synthetic inputs. No new data files.
- `sources/` is tested against **recorded HTTP responses at the boundary only** — including a
  recorded **empty-200 from TNM** and a recorded **NAD27 USMIN response**, so invariants 2 and 1 have
  tests that bite. No internal mocking.
- `fieldkit/` is tested on synthetic candidates: GPX round-trips, the 6342 → 4326 reprojection is
  asserted numerically, and an `origin = field` observation with no candidate link survives a
  write-read cycle.
- The DTM experiment and the corridor run are **manually-run scripts, not CI** — fixtures are far
  too large to commit.

## Open research tasks

1. **MLRS claim retrieval.** `reports.blm.gov/reports/MLRS` is a reporting tool, not a service. Route
   to scripted access unverified.
2. **Withdrawal boundaries.** Still unresolved from the G1 spec; targets in affected areas classify
   `unknown`, which fails safe.
3. **The poundage question**, and whether Topaz Point Picnic Ground is itself collecting-excluded.
   One call to South Platte Ranger District, (303) 275-5610.
4. **mindat localities in the district** — Devils Head Mine, Long Hollow, Rusty Pick, Denver Mine —
   as a cross-check on transect placement. mindat warns its own coordinates are regional, not
   survey-grade, so these inform placement and are never scored against.

## Changes this design makes to `docs/roadmap.md`

To be applied when this design is implemented, not before:

- **C13** — moves from "before any batholith-wide run" to **in scope for this design**, with the
  corridor-as-one-window reasoning recorded.
- **G3** — strengthened: measured per-cell DTM noise partly supersedes the ground-return density
  proxy.
- **G5** — remains deferred, but the *reason* is upgraded from "not visible at this scale" to "cannot
  occur with a single window".
- **M1** — a bounded five-configuration form is executed; the full sweep remains open.
- **M3** — reduced form: transect-generated labels replace historical-quad georeferencing as the
  ground-truth route, with the ±12–40 m accuracy argument recorded.
- **M4** — minimal GPX import built; full track matching remains open.
- **C2** — pulled earlier than its stated trigger, as a desk-only sanity check where the delivered
  DEM's known weakness does not matter. The two-pass upgrade itself remains open.
- **C9** — partially discharged: the road-corridor AOI makes reachability structural.
- **New concession** — the noise-floor estimate is repeatability, not absolute accuracy. Better
  version: flight-line overlap differencing in sidelap zones. Trigger: if the half-split figure and
  the road-planarity figure disagree materially.

## Appendix — verified facts

Everything below was exercised against live services on 2026-08-03 unless noted.

**Anchor.** Topaz Point Picnic Area, 39.2577683, −105.1191561, 8,809 ft; a.k.a. Virgins Bath Picnic
Ground; Devils Head 7.5′ quad.

**FSR 300.** USFS `EDW_RoadBasic_01/MapServer/0`. Crushed aggregate, operational maintenance level 3
(suitable for passenger cars), `loc_error = NO ERROR`, 18.75 mi within the query box. Closest vertex
**94 m** from the anchor; extends **11.7 km north / 17.8 km south**. Adjacent named routes returned:
`TOPAZ POINT PG`, `LONG HOLLOW`, `DAKAN MTN`, `DEVILS HEAD CG`, `DEVILS HEAD TH/CG`,
`DEVILS HEAD CG SPUR`, `JACKSON CREEK NORTH/SOUTH`, `CABIN RIDGE PG`, `RIM`, `DUTCH FRED`,
`WATSON PARK`, `NORTH RAINBOW FALLS`.

**LPC tiles.** ~60–94 MB each, 1 km². Grid anchored on UTM 13N, verified against tile `48604345`
(easting 486 km, northing 4345 km, spanning −105.1623→−105.1507 lon, 39.2542→39.2632 lat). 1 m DEM
tiles are ~280 MB.

**Toolchain.** PDAL **2.10.2** with `filters.smrf`, `filters.pmf`, `filters.csf`, `filters.divider`.
GDAL **3.13.2**. Python **3.12.13**. `rasterio` and the `pdal` Python bindings are not yet installed;
`pdal` has **no prebuilt wheel** for this platform, which is why the CLI came from Homebrew.
Disk: **163 GB free** — materially more than the ~13 GB ADR 0001 was written against, though the
batholith-wide conclusion is unaffected.

**Traps.** MRDS `bbox` silently ignored (697 MB response). TNM empty-200 with no error field. USMIN
NAD27 and `points-high`/`points-low`/`polygons` typenames. USFS road fields lowercase.
