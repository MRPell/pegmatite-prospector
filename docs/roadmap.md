# Roadmap

Where the design deliberately trades accuracy for simplicity, where the methods can be improved, and
what should trigger revisiting each choice.

The purpose of this document is to keep concessions **visible**. A simplification that nobody records
becomes an unexamined assumption, and then becomes a wrong answer nobody questions.

Two things are tracked separately:

- **Concessions** — we knowingly chose the simpler option. Each carries a better version and a trigger.
- **Gaps** — genuinely missing from the design, not a deliberate trade. These are more urgent.

---

## Gaps (not deliberate — should be closed early)

### G1. Land status and collecting legality is not modeled — **CLOSED, own spec**

The design ranked ground by geology and detectability, with no representation of whether you may
legally collect there. Pike National Forest is largely open to hobby collecting, but the AOI abuts
private inholdings, active and lapsed mining claims, withdrawn areas, and the Devil's Head
Recreation Area. A ranked list that surfaces targets you cannot legally dig is worse than useless —
it wastes field trips, which are the scarcest resource in the whole system.

Now specified in
[2026-07-27-land-status-design.md](superpowers/specs/2026-07-27-land-status-design.md), and added to
the phase (a) plan.

The framing above was wrong in one respect worth preserving. "Hard filter applied before ranking"
conflates layers whose geometries are not comparable: BLM distributes claims geocoded to the
affected *quarter section* (~160 acres, against a 20-acre lode claim), while ownership and
designation boundaries are mapped features. The resolution is that each layer applies with the force
its positional accuracy earns — designations and ownership mask, claims only flag — and that the
policy is **exclude what can never be legal, annotate what needs permission**, since permission is
obtainable on private land and claims but not in wilderness.

### G2. Nothing penalizes already-worked ground

Every evidence layer rewards proximity to known productive localities, so the top of the ranked list
will be the places generations of collectors have already stripped. That is correct behavior for
calibration and wrong behavior for the actual goal.

Needs a **novelty term**: a penalty on proximity to known localities and to high-density detected
workings, tunable so you can ask either "where did they dig?" (phase a) or "where didn't they?"
(the real question). Same evidence stack, inverted objective.

**Priority: high.** Must exist before the phase (b) output is taken seriously.

### G3. Detection blind spots are not reported — **CLOSED, folded into the spec**

Under dense canopy some cells receive few or no ground returns. The detector will report no
candidates there, and that is indistinguishable in the output from "no candidates exist there."

Fix: compute **ground-return density per cell** from the point cloud and publish it alongside
candidates, so every negative result carries a confidence. A map of *where we cannot see* is nearly
as valuable as the candidate list — it tells you where the lost workings could still be hiding
despite the model finding nothing.

**Priority: high**, and it belongs in phase (a) — the data is already in hand at that point.
Now specified as part of `detect/` and the phase (a) data flow.

### G4. Lapsed mining claims are not used as evidence

BLM publishes *closed* claims as a separate service alongside active ones
(`BLM_Natl_MLRS_Mining_Claims_Closed`). A lapsed claim is a recorded historical judgment that
something was worth locating — the same reasoning that makes detected workings evidence for
prospectivity in the parent spec, but already digitized and requiring no detection at all.

This is an **evidence layer**, not a legality constraint, and belongs in `evidence/` rather than
`landstatus/`. The adapter written for active claims covers it at near-zero marginal cost, so the
only real work is deciding how claim density normalizes to 0–1 and how far to buffer against
quarter-section positional error.

Also relevant to M3: claim records carry locator names and dates, which may georeference workings no
map shows.

**Priority: high**, and cheap. Do it when `evidence/` is built, not before — `landstatus/` lands
first and hands over a working adapter.

---

## Concessions

| # | Concession | Better version | Trigger to revisit |
| --- | --- | --- | --- |
| C1 | Rule-based morphometric detection, hand-tuned thresholds | Supervised segmentation on lidar derivatives. Published work exists on deep transfer learning for historic mining-pit detection, so this need not start from zero labels | Register accumulates low hundreds of adjudicated candidates |
| C2 | Phase (b) uses USGS-delivered 1 m DEM, whose ground classification we rejected for phase (a) | Two-pass: reconnaissance on delivered DEM, then re-process the point cloud only for top-ranked tiles | As soon as phase (b) produces a shortlist. This is the cheapest high-value upgrade in the table |
| C3 | Hand-set overlay weights | Weights-of-evidence or logistic regression fit to confirmed/rejected outcomes | Enough field-adjudicated positives *and* negatives to fit without overfitting. Negatives are the hard part |
| C4 | Single-scale detection | Multi-scale, shape-aware: pits are circular, trenches linear, adits notch a slope, spoil piles are mounds. Different scale and anisotropy signatures | Phase (a) false-positive review shows shape confusion is a leading error mode |
| C5 | Only the 2023 QL1 acquisition is used | **Multi-vintage DEM differencing** across 2016/2018/2020/2023 to find recent digging — other collectors' activity is itself strong evidence of a productive site | Any time after phase (a). Needs careful co-registration; differing QL makes this noisy |
| C6 | Structure from DEM lineaments only | Mapped faults and joint sets from CGS, plus orientation statistics. Test whether known pocket localities cluster on a preferred joint orientation — if they do, that is a genuinely strong predictor and possibly publishable | After phase (a), once known-locality coordinates are compiled |
| C7 | Imagery used as context only | Spectral detection of clay/kaolinite alteration (pocket zones are clay-rich) via Sentinel-2 SWIR or ASTER | Low expected value here — conifer canopy defeats it at Devil's Head. Worth trying only on sparse/rocky exposures |
| C8 | No geochemistry | Portable XRF soil sampling; published ML+pXRF workflows exist for pegmatite exploration | Only after a field shortlist exists. Instrument access is the constraint, not method |
| C9 | Accessibility not modeled | Slope-weighted least-cost walk-in paths from roads and trails, to sort the shortlist by effort | When the shortlist is long enough that trip planning matters |
| C10 | Register is single-user, local, no history | Versioned observations rather than mutable status, so a re-visit that overturns an earlier call is preserved rather than overwritten | If the register ever informs C1 or C3 — training on overwritten labels loses the disagreements, which are the informative cases |
| C11 | No county parcel data. USFS SurfaceOwnership covers inholdings inside the proclamation boundary; ground outside it classifies `unknown` | County parcel integration across the batholith — Douglas, Teller, El Paso, Park, Jefferson, Fremont | When `unknown` targets start appearing near the top of the ranked list. Six-plus county portals with differing formats and licence terms is real work, and most of the AOI is inside the forest |
| C12 | Mining claims applied at quarter-section resolution (~160 acres) as a flag, never a mask | Actual claim footprints derived from GLO and mineral survey plats — which is already open research task 3, so the two reinforce each other | When a claimed quarter section blocks a target you actually want to visit |

---

## Method improvements

Not concessions — places where the chosen approach can be measurably sharpened.

**M1. DTM generation tuned for microtopography preservation.** The spec says "run our own SMRF." The
improvement is to treat filter choice as an experiment: parameter-sweep SMRF against PMF and CSF, and
score each on recovery of *known* pits. This is the highest-leverage tuning in the project because
every downstream stage inherits the DTM's losses, and it is directly measurable rather than a matter
of taste.

**M2. Systematic visualization comparison.** The spec lists local relief, VAT, openness, sky-view
factor, multi-azimuth hillshade. The improvement is comparing them on known workings rather than
picking a favorite — the literature is consistent that VAT and openness variants outperform plain
hillshade, but the margin is site-specific.

The first `terrain/` plan deliberately builds only what the detector consumes — local relief, slope,
Laplacian curvature — plus hillshade for visual adjudication at the exit gate. **Openness, sky-view
factor, VAT, and TPI are deferred to M2**, because choosing them before the comparison exists is
guessing at which visualization wins. Local relief is also implemented as a Gaussian high-pass
rather than Hesse's full LRM (which interpolates a purged surface through zero crossings): one
tunable instead of four, and M2 is where that shortcut gets tested. Curvature is total (Laplacian)
only, with no profile/plan split, until something downstream distinguishes them.

**M3. Ground-truth expansion.** The 5–20 known features are the binding constraint on everything.
Georeferencing historical topo sheets, GLO plats, and mineral survey plats to grow that set does more
for model quality than any algorithmic change. Treat label acquisition as first-class work, not
preparation.

**M4. Field round-trip.** GPX import that auto-matches field tracks and waypoints to candidates, so
adjudication is a few minutes after a trip rather than a chore that never happens. The feedback loop
only compounds if it is frictionless.

**M5. Detector calibration transfer test.** Because the whole batholith is one QL1 acquisition,
thresholds *should* transfer. That is an assumption worth testing: calibrate at Devil's Head, then
measure recall on known workings at Crystal Peak/Lake George. If it transfers, confidence in phase
(b) rises sharply. If it doesn't, we've learned something important cheaply.

**M6. Mixed-scene discrimination measurement (settled).** `tests/detect/test_discrimination.py`
built a synthetic 400x400 cell (0.5 m) scene with 5 planted workings (pit + 6 m-offset spoil mound,
volume-conserving) and 6 planted natural depressions (pit, no mound), on a gentle 0.08/0.04 m/m
plane. Pairing separated the two populations perfectly on the clean scene: all 5 workings paired,
all 6 naturals unpaired, and detection recovered exactly the 11 planted depressions with zero false
positives from the plane, the gradient, or Gaussian-ring artefacts around any pit. Getting there
required one config change: `spoil_search_radii` moved from 6.0 to 9.0 pit radii. The reason is that
`equivalent_diameter_m` measures *retained* depression size (`depression_depth` only fills to the
downhill spill point — see its docstring), and on this scene's slope a nominal 3 m pit retains a
footprint nearer 1.5 m across, shrinking the pit-radii unit the search annulus is expressed in. 6.0x
the shrunk radius no longer reached the 6 m-offset spoil; 9.0x does, without pairing anything at 6.0x
that shouldn't have paired.

Under 5 cm Gaussian DTM noise (the D23 acquisition's tested vertical accuracy), all 5 workings still
paired and no natural depression paired — but one planted natural pit ((330, 60) in row/col) dropped
below `min_diameter_m`/`min_depth_m` and was lost entirely (not misclassified — just no candidate
survives that pixel). No false pairing occurred under noise at the calibrated `spoil_search_radii`.

This also settles the question Task 8's review raised: whether `spoil_min_volume_ratio` /
`spoil_max_volume_ratio` ([0.3, 4.0]) does any real discriminating, or whether proximity and the
0.15 m height floor carry the separation alone. On the clean scene the window is inert — nothing
in this scene needs it, because every candidate mound is either the true 3.13x-ratio spoil heap or
well outside the height floor. But with the volume window opened to a no-op (`[0.0, 1e9]`) and 5 cm
noise applied, 3 of the 6 natural depressions falsely paired with noise-texture mounds at ratios
0.078-0.103 — heights (0.156-0.188 m) that clear the 0.15 m floor and distances (1.7-6.6 m) inside
the search annulus. Restoring the [0.3, 4.0] window rejects all three. The volume window is load-
bearing specifically as noise robustness, even though it is inert on noise-free geometry — the
Task 8 concern (the window is too wide to matter) is not supported; the window matters exactly under
the noisy conditions the detector will actually see.

## Sequencing

**Phase (a), as specified** — plus G3 (blind-spot mapping) and M1 (DTM experiment), both of which need
the point cloud already in hand and would be wasteful to bolt on later, and G1 (`landstatus/`), built
against the small Devil's Head AOI where it is cheap to write and verifiable by eye. Note the
asymmetry recorded in the G1 spec: at phase (a) land status attributes targets *after* detection and
must not mask beforehand, because known workings inside closed ground are calibration ground truth.

**Before phase (b) output is trusted** — G2 (novelty term). Without it the ranked list points at
exhausted ground.

**First upgrades after phase (b)** — C2 (two-pass point-cloud re-processing of top tiles), C5
(multi-vintage change detection), M5 (transfer test to Crystal Peak). All three are high value
relative to effort.

**When `evidence/` is built** — G4 (lapsed claims as an evidence layer), which inherits a working
adapter from G1.

**Deferred until the register has data** — C1, C3, C10. These are blocked on adjudicated outcomes, and
no amount of engineering brings them forward.

**Low expected value, recorded for completeness** — C7, C8.
