# pegmatite-prospector — design

**Date:** 2026-07-27
**Status:** approved, not yet implemented

## Purpose

Rank terrain in the Pikes Peak batholith, Colorado, by likelihood of containing (1) undocumented
historical prospect workings and (2) undiscovered miarolitic pegmatite pockets.

The motivating case is the "lost" Devil's Head topaz pocket, Douglas County — worked in the 1880s,
never reliably relocated. Devil's Head is the calibration district; the batholith is the goal.

## Geological framing

The target is **not** a classic pegmatite dike. Devil's Head sits in the ~1.08 Ga anorogenic Pikes
Peak batholith, and its topaz comes from **miarolitic cavities** — originally fluid-filled pockets
preserved because the granite crystallized at shallow depth. Geochemically these are **NYF-type**
(Nb-Y-F), not LCT. Mindat catalogs the area as the "Devils Head Pegmatite Mining District" with
sub-localities including Long Hollow.

This matters for the model. The target is a **pocket zone**, not a mappable body: metre-scale, inside
small pegmatite bodies. Secondary accounts of Peacock (1945) describe the largest pocket as roughly
1.5 × 2.4 ft within a pocket-bearing zone 3–5 ft deep; the frequently repeated 1880s pocket (50 ft
long, 4–15 ft wide, 4 ft thick, with topaz, microcline, cassiterite, fluorite) is at the large end.

A model that ranks "where are pegmatites" answers the wrong question. The discriminator is *which*
pegmatites are miarolitic, which is a function of proximity to late intrusive centers (Lake George,
West Creek, Sugarloaf Peak, Mount Rosa, Redskin stock, Tarryall) and of structural setting.

### Provenance caveats

- The Peacock (1945) *American Mineralogist* PDF is a scanned image; its text could not be
  extracted. All pocket dimensions above are **secondary and unverified against the primary source**.
  Obtaining the paper text is an early research task, not an implementation task.
- The widely repeated claim that the original excavation was buried by a landslide has **no primary
  historical evidence** behind it. A competing and more mundane hypothesis deserves equal weight:
  hand-dug pockets in decomposed granite backfill and revegetate within decades, and 1880s locality
  descriptions were often quad-scale vague. "Lost" may simply mean "never precisely recorded."
  The model must not encode landslide burial as an assumption.

## What is *not* in scope

Direct geophysical detection of topaz. Established for the record, since it is the intuitive first
idea and it does not work:

- GPR and seismic methods cannot detect topaz. GPR at 100–250 MHz can image pegmatite/granite
  contacts and open voids a few metres into dry weathered granite, but pockets are typically
  clay/kaolin-filled, which destroys the dielectric contrast and attenuates the signal. Useful as
  last-metre confirmation over a cleared target; useless as a search tool.
- ERT images geometry, alteration, and weathered zones — not crystals.
- Magnetometry is poor for pegmatite bodies (weakly magnetic), though it maps host structure.
- Ultrasound is not applicable.

Three techniques *are* worth field consideration later, and are recorded here so they are not
rediscovered from scratch:

- **Gamma-ray spectrometry** (handheld scintillometer or drone radiometry) is the standard modern
  pegmatite tool. Caveat specific to this area: Pikes Peak Granite is itself radioelement-rich, so
  absolute counts will not discriminate. Ratio work (Th/K, U/Th) is required to isolate the
  fractionated pegmatite signature and its accessory zircon/fluorite/columbite.
- **Piezoelectric spectrometry** responds to quartz and was tested by the EU GREENPEG project for
  buried NYF pegmatites. Closest existing method to detecting a quartz-lined cavity directly.
- **Seismic refraction / MASW** measures depth-to-bedrock. This is the direct test of the
  landslide-burial hypothesis: whether a suspected slide bench carries 2 m or 15 m of colluvium.

No published lidar or geophysical survey aimed at relocating the Devil's Head pocket was found.

## Data

### Primary elevation source

USGS 3DEP project **`CO_ArapahoRooseveltPikeNF_D23`**:

| Property | Value |
| --- | --- |
| Quality Level | **1** |
| Spec | Lidar Base Specification 2024 rev. A, LAS 1.4 |
| Collection | 2023-07-26 → 2023-10-30 |
| Contractor / sensor | Woolpert, Inc. / Leica TerrainMapper |
| DEM ground sample distance | 0.5 m |
| Tested vertical accuracy | NVA RMSEz 5.48 cm (point cloud), 5.54 cm (DEM) |
| Horizontal / vertical CRS | EPSG:6342 (NAD83(2011) UTM 13N) / EPSG:5703, GEOID18 |
| Published | LPC 2025-11-25; derived 1 m DEM 2026-03-20 |

Verified by probing the TNM Access API: this project covers **every** named miarolitic intrusive
center — Devil's Head, Crystal Peak/Lake George, West Creek, Sugarloaf Peak, Mount Rosa,
Redskin/Tarryall, Pikes Peak summit, Manitou. All 12 probe points returned D23 tiles.

This is a significant advantage. The whole batholith is covered by one QL1 acquisition — one sensor,
one season, one spec. Detection thresholds calibrated at Devil's Head transfer batholith-wide without
the cross-project bias that normally undermines this kind of model. Predecessor coverage
(`CO Central Western 2016`, `CO_DRCOG_2020_B20`, `CO_ParkFremontCuster_2018_C21`,
`CO_EasternColorado_2018_A18`) is materially weaker and is not used except as a change-detection
reference.

Feasibility of the detection task at this resolution: published archaeology detects hunter-gatherer
cache pits of 1–2 m diameter and 0.3–0.6 m depth under forest canopy. A prospect pit with a spoil
pile is a larger, higher-contrast signal. Collection was leaf-on, but the canopy here is
ponderosa/Douglas-fir, so leaf-off would not have helped; QL1 pulse density is what buys ground
returns.

### Supporting sources

| Source | Role |
| --- | --- |
| TNM Access API | Scriptable tile discovery (`tnmaccess.nationalmap.gov/api/v1/products`) |
| **USMIN** prospect- and mine-related features | Mine/prospect symbols digitized from historic 7.5′/15′ quads. Ground truth *and* evidence layer |
| USGS topoView historical quads | 1880s–1950s series may show workings dropped from modern maps |
| Colorado Geological Survey GIS portal | Quad-level geologic mapping |
| USGS SGMC, MRDS | Statewide geology, occurrence points |
| **BLM GLO plats / mineral survey records** | Underused: 1880s claim surveys often georeference workings no later map shows |
| NAIP, Sentinel-2 | Imagery context, clearing detection |

## Architecture

Single Python package, pinned to a **3.12 venv** — the system default is 3.14.4, which predates
reliable prebuilt `rasterio`/`GDAL`/`PDAL` wheels. Layered so the network and the math never touch.

```
pegmatite_prospector/
  sources/    network boundary — the ONLY layer that does I/O
  terrain/    DEM array -> derivative arrays. pure functions
  detect/     derivatives -> candidate features
  evidence/   geology layers -> normalized prospectivity rasters
  rank/       evidence + candidates -> scored targets
  targets/    the target register (persistent, long-lived)
  cli.py      orchestration
```

### Core structural insight

There are two target types, requiring different methods, which compose in **both** directions:

1. **Historical workings** — anthropogenic microtopography. A detection problem on lidar.
   Objectively verifiable, with quasi-labels available from USMIN and known localities.
2. **Undiscovered pockets** — a geological prospectivity problem. No direct signal; inferred from
   evidence layers.

A detected pit inside a high-prospectivity zone is a top-ranked target. Conversely, detected pits are
**evidence for** prospectivity: 1880s miners found pockets by surface indication, so their diggings
mark where that succeeded. That second direction is how the project escapes the no-labels problem
without requiring hundreds of field visits.

### Modules

**`sources/`** — one adapter per source, each returning a GeoDataFrame or a windowed raster array.
Nothing above this layer knows HTTP exists.
`tnm.py`, `lidar.py` (LAZ fetch + PDAL, calibration only), `dem.py` (`/vsicurl` windowed streaming),
`usmin.py`, `mrds.py`, `sgmc.py`, `cgs.py`, `topoview.py`.

**`terrain/`** — local relief model, multi-azimuth hillshade, VAT, slope, curvature, openness, TPI.
Array in, array out, no I/O.

**`detect/`** — closed-depression extraction by fill-difference, then morphometric filters on size,
depth, and circularity. The critical component is **pit–spoil pairing**: a prospect pit has an
adjacent mound of displaced material, and that paired signature is the main discriminator against
natural depressions (treefall pits, boulder hollows, drainage features). Whether pairing works is the
single largest technical risk in the project — without it, candidate lists drown in false positives.

`detect/` also produces a **coverage raster**: ground-return density per cell, computed from the
point cloud. Under dense canopy some cells receive few or no ground returns, and the detector will
report no candidates there — which in the output is otherwise indistinguishable from "no candidates
exist there." Every negative result must therefore carry a confidence derived from this raster. The
map of *where we cannot see* is nearly as valuable as the candidate list: it is where a lost working
could still be hiding despite the model finding nothing.

**`evidence/`** — each layer is a named function producing a normalized 0–1 raster *plus a written
rationale*: proximity to late intrusive centers, granite facies from SGMC/CGS, lineament and
fracture-intersection density from the DEM, detected-workings density (the feedback edge from
`detect/`).

**`rank/`** — weighted overlay. Weights live in a config file, never in code, so each revision is a
reviewable diff.

**`targets/`** — the target register: a GeoPackage of candidates carrying status
(`unvisited` / `desk-rejected` / `field-confirmed` / `field-rejected`), notes, and GPS. This is the
feedback loop, and the artifact that outlives every other part of the system. It converts mixed
desk/field validation into accumulating evidence.

Primary output is a GeoPackage opened in QGIS. No web UI.

## Data flow

**Phase (a) — Devil's Head calibration (~25–40 km²)**

1. `tnm` discovers LPC tiles for the district AOI.
2. Download ~20–40 tiles (~3–5 GB). This is the only bulk download in the system.
3. `sources.lidar` runs PDAL SMRF to **reclassify ground**, then generates a 0.5 m DTM.
   We do not trust USGS class 2: the project report lists only the minimum classification set
   (1, 2, 7, 9, 17, 18, 20) and states that classification beyond the minimum is not verified by
   USGS. Standard ground filters are tuned to produce smooth terrain and will smooth away a 0.3 m
   depression — precisely the signal being hunted.
4. `terrain` derivatives at 0.5 m.
5. `detect` produces candidates **and the coverage raster** (ground-return density per cell).
6. Score against ground truth: USMIN symbols in AOI, mindat coordinates, georeferenced historical
   topos.
7. Tune thresholds in config; inspect top false positives.
8. Write to the target register, with candidates attributed by coverage confidence and the
   low-coverage extent published as its own layer.

**Phase (a) exit gate.** The detector must recover most known workings in the district. If it cannot
find pits people already know about, it will not find lost ones.

Stated honestly: the ground-truth set is probably 5–20 features. A recall figure computed on ~12
positives is a **sanity check, not a validation**. It can demonstrate the detector is broken; it
cannot demonstrate it is good. No downstream decision should treat that number as authoritative.

Because of that, the gate is deliberately **a human judgment call, not a numeric threshold** — the
detector's candidate list and its top false positives get inspected, and the decision to proceed is
made explicitly. No automated pass/fail check is specified, because any threshold set here would be
false precision.

**Phase (b) — batholith-wide**

1. Tile the batholith on the DEM grid.
2. Per tile, resumably: stream a window via `/vsicurl` → derivatives → detect → **keep candidate
   vectors, discard rasters**.
3. Evidence layers compute at 10–30 m, not 0.5 m. Prospectivity has no business being sub-metre, and
   the coarser grid is what makes 3,000 km² tractable.
4. `rank` → scored targets → register.

Phase (b) is gated behind the phase (a) exit gate. The speculative half of the project does not begin
until the objectively verifiable half works.

## Storage strategy

Per [ADR 0001](../../decisions/0001-stream-rather-than-store.md): stream rather than archive.
Bulk acquisition is infeasible — 9,188 LPC tiles (~1.1 TB) over the batholith bbox, against ~13 GB
free disk. Batholith-wide work streams and persists only vectors. Raw point-cloud download is
confined to the Devil's Head calibration district.

## Failure modes

Two things will actually go wrong. No speculative handling beyond them.

**Network.** A tile manifest with per-tile status, checkpointed; runs resume. A failed tile is
recorded and skipped, never fatal — a 9,000-tile job must not die on tile 4,000.

**Silent CRS mismatch.** The failure that produces confidently wrong answers rather than errors, and
the real risk in a project joining eight sources. Lidar is EPSG:6342 / 5703 / GEOID18; USMIN, MRDS,
and SGMC differ. Every source adapter **asserts** its CRS at the boundary and reprojects explicitly.
No implicit handling anywhere.

## Testing

TDD on `terrain/` and `detect/` against synthetic DEMs with injected pits of known geometry:

- a 2 m diameter × 0.4 m deep pit is detected
- a 0.1 m dimple is rejected
- pit–spoil pairing fires on paired features and not on lone depressions

These need no data files. `sources/` is tested against recorded HTTP responses at the boundary only —
internal code is never mocked. The Devil's Head recall check is a manually-run calibration script,
not CI: fixtures are too large to commit and `data/` is gitignored.

## Implementation scoping

This spec describes the whole system, but it is **not** a single implementation plan. The first plan
covers **phase (a) only** — `sources/{tnm,lidar}`, `terrain/`, `detect/`, and `targets/`, ending at
the phase (a) exit gate. `evidence/`, `rank/`, and batholith-wide streaming (`sources/dem`) get their
own spec and plan once the gate is passed, informed by what calibration actually shows.

## Open research tasks

Not implementation work, but blocking on accuracy:

1. Obtain extractable text of Peacock (1945) to replace secondary pocket descriptions.
2. Locate Cross & Hillebrand's original description (with the W. B. Smith appendix on Devil's Head
   topaz) for primary locational detail.
3. Pull BLM GLO / mineral survey plats for the district — the most likely source of a georeferenced
   1880s working.
