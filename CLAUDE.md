# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository state

**Docs only. No code exists yet.** The repository currently contains a README, one ADR, and two
approved design specs. There is no package, no build tooling, no test suite, and therefore no build,
lint, or test commands to run. Do not invent them, and do not assume a Makefile or `pyproject.toml`
exists until one is committed.

The first implementation plan covers phase (a) only. See "Phase gating" below.

## Environment (decided, not yet created)

Python **3.12**, in a venv. This is not a preference — the system default is 3.14.4, which predates
reliable prebuilt `rasterio` / `GDAL` / `PDAL` wheels. Building those from source is not an
acceptable cost. Any tooling added must pin 3.12.

## What this project is

A GIS workflow ranking Pikes Peak batholith terrain (~3,000 km², Colorado) for two things: (1)
undocumented historical prospect workings, and (2) undiscovered miarolitic pegmatite pockets. Devil's
Head, Douglas County, is the calibration district; the batholith is the goal.

### Domain framing that prevents wrong work

- The target is **miarolitic cavities of NYF affinity**, not LCT pegmatite dikes. A model ranking
  "where are pegmatites" answers the wrong question. The discriminator is *which* pegmatites are
  pocket-bearing — a function of proximity to late intrusive centers and of structural setting.
- The target is metre-scale and inside small bodies. It is a **pocket zone**, not a mappable body.
- **Do not encode landslide burial as an assumption.** The widely repeated claim that the original
  1880s excavation was buried by a landslide has no primary historical evidence. A mundane competing
  hypothesis — hand-dug pockets backfill and revegetate within decades, and 1880s locality
  descriptions were quad-scale vague — carries equal weight.
- Direct geophysical detection of topaz does not work and is out of scope. GPR, ERT, magnetometry,
  and ultrasound are each ruled out for stated reasons in the parent spec. Do not re-propose them.

## Architecture

Layered so that the network and the math never touch:

```
pegmatite_prospector/
  sources/      network boundary — the ONLY layer that does I/O
  terrain/      DEM array -> derivative arrays. pure functions
  detect/       derivatives -> candidate features
  landstatus/   land status -> categorical collect_status classes
  evidence/     geology layers -> normalized 0-1 prospectivity rasters
  rank/         evidence + candidates -> scored targets
  targets/      the target register (persistent, long-lived)
  cli.py        orchestration
```

### Invariants

These span multiple modules and are the things most easily broken by a well-meaning local change.

- **`sources/` is the only layer that performs I/O.** Nothing above it knows HTTP exists.
- **Every source adapter asserts its CRS at the boundary and reprojects explicitly.** Silent CRS
  mismatch is the named top risk: it produces confidently wrong answers rather than errors, in a
  project joining eight-plus sources. Lidar is EPSG:6342 / EPSG:5703 / GEOID18; USMIN, MRDS, and SGMC
  differ. No implicit handling anywhere.
- **Overlay weights live in a config file, never in code**, so each revision is a reviewable diff.
- **`landstatus/` is categorical and must never become an evidence layer.** `evidence/` produces
  weighted 0–1 rasters; `landstatus/` produces classes that gate and sort. Legality must not enter
  the prospectivity score — keeping the score a purely geological statement is what leaves it
  fittable to field outcomes later (roadmap C3).
- **`targets/` outlives everything else.** It is the feedback loop and the artifact of record.

### The structural insight worth not losing

Detection and prospectivity compose in **both** directions. A detected pit inside a
high-prospectivity zone is a top-ranked target; and detected pits are themselves *evidence for*
prospectivity, because 1880s miners found pockets by surface indication. That second direction is how
the project escapes having almost no labels without requiring hundreds of field visits.

## Data constraints

Per [ADR 0001](docs/decisions/0001-stream-rather-than-store.md): **stream rather than archive.** The
batholith bbox holds 9,188 LPC tiles (~1.1 TB) against ~13 GB free disk. Batholith-wide work streams
windowed rasters via GDAL `/vsicurl/` and persists only compact vectors. Raw point-cloud download is
confined to the Devil's Head calibration district (~20–40 tiles, ~3–5 GB).

`data/` is gitignored, as are `*.laz`, `*.las`, `*.tif`, `*.gpkg`. Never commit geospatial data.

Elevation source is USGS 3DEP `CO_ArapahoRooseveltPikeNF_D23` — QL1, 0.5 m DEM GSD, one sensor, one
season, one spec, covering every named miarolitic intrusive center. That single-acquisition coverage
is a real advantage: thresholds calibrated at Devil's Head should transfer batholith-wide without
cross-project bias.

USGS ground classification (class 2) is **not** trusted. The project report lists only the minimum
classification set and states classification beyond it is unverified; standard ground filters smooth
away the 0.3 m depressions being hunted. Phase (a) reclassifies ground with PDAL SMRF.

## Phase gating

Phase (b) is gated behind the **phase (a) exit gate**: the detector must recover most known workings
in the Devil's Head district. The gate is deliberately a **human judgment call, not a numeric
threshold** — the ground-truth set is roughly 5–20 features, so a recall figure computed on it is a
sanity check that can prove the detector broken but cannot prove it good. Any threshold set there
would be false precision. Do not add an automated pass/fail check.

One asymmetry that is easy to get wrong: at phase (a), `landstatus/` attributes targets *after*
detection and must **not** mask beforehand, because known workings inside closed ground are
calibration ground truth. Only at phase (b) does the mask additionally prune the tiling grid.

## Testing posture

TDD on `terrain/`, `detect/`, and `landstatus/` against synthetic inputs with known geometry — no
data files required. `sources/` is tested against recorded HTTP responses **at the boundary only**;
internal code is never mocked. The Devil's Head recall check is a manually-run calibration script,
not CI, because fixtures are too large to commit.

## Documentation discipline

Three doc types, each with a distinct job. Keeping them distinct is the point.

- `docs/superpowers/specs/` — approved designs. Written before implementation, via brainstorming.
- `docs/decisions/` — ADRs, each with a **"Revisit when"** section.
- `docs/roadmap.md` — the concession ledger. Its stated purpose: "a simplification that nobody
  records becomes an unexamined assumption, and then becomes a wrong answer nobody questions."

The roadmap separates **gaps** (genuinely missing, urgent) from **concessions** (knowingly chose the
simpler option). Every concession carries a *better version* and a *trigger to revisit*.

When a simpler option is worth doing now and a better one exists, build the higher-value-now option
and record the better one in the roadmap with its trigger — rather than blocking on the choice or
silently taking the cheaper path.
