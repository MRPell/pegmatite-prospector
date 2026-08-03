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

### G5. Phase (b) tiling has no overlap-buffer requirement, and the failure is silent

Three known border artefacts in `terrain/` argue for an overlap buffer: `gaussian_filter` replicates
edge values, `np.gradient` uses one-sided differences at array borders (twice over, for curvature),
and depressions touching a tile border are left unfilled by design. Sized from artefact reach alone
(~2-3 sigma) the buffer is roughly 30 px. **That magnitude is wrong** — those artefacts are not the
binding constraint.

The binding constraint is `find_spoil`'s search reach, which scales with pit size. At
`spoil_search_radii=9.0` and 0.5 m cells, measured: a 2 m pit searches 15.2 px, 4 m 30.9 px, 6 m
47.9 px, 10 m 84.5 px, and 30 m **262.3 px**. `max_diameter_m=30.0` puts every one of those in scope.

The failure mode is what makes this a gap rather than a nicety. A pit inside the buffer whose spoil
falls *outside* the loaded window is detected but **unpaired** — silently demoted from top-ranked
working to unremarkable depression, with nothing in the output to indicate it happened. Losing the
pairing is losing the one discriminator the detector is built around.

Fix: size the buffer as `spoil_search_radii * max_diameter_m / 2 / cellsize`, about **270 px** at the
committed config — or cap `max_diameter_m` to shrink it. Record the formula rather than the number:
it moves whenever either config value moves.

The second half of the fix is the opposite of the obvious one: **do not drop candidates found in the
buffer.** Crop experiments measured detection and pairing robust down to a 14 px margin (spoil paired
at 5.89 m, volume ratio 3.281 against 3.132 for the same mound on the full tile). Buffer candidates
are not unreliable — they are *duplicated*. Dropping them loses every working whose pit happens to
sit in a buffer. Deduplicate by georeferenced position instead. This is a second, independent reason
`Candidate` wants a stable identity field, which is deferred to phase (b) along with the cross-tile
stitch.

**Priority: high.** Must be settled in the phase (b) tiling design, before any tiled run.

### G6. The phase (a) exit gate remains unargued — the desk check could not test recall

The desk sanity check ran the detector against mapped USMIN features on the delivered 1 m DEM and
established something real: the pipeline works end to end — discovery, CRS assertion, windowed
`/vsicurl` read, detection — on live data. It established **nothing about recall**, and could not
have.

The reason is a size-class mismatch, not a bug. `DetectConfig` accepts 1–30 m features; every mapped
feature within reach of the anchor is an open pit or a quarry, 100 m and up. Those are rejected **by
design**, so both outcomes are uninformative: a miss is correct behaviour, and a hit is a candidate
that happens to lie near a ±12–40 m point. The gate the parent spec sets — *does the detector recover
most known workings at Devil's Head* — is untouched by this.

What would move it is mapped features **inside** the detector's window. USMIN types 9 features as
"Prospect Pit" in the whole 55 × 44 km search box, and none within 5 km of the anchor. That is the
cheapest available step toward a recall figure, and it is still a thin one — which is exactly why the
spec puts the real evidence in the field transects rather than in any database.

**Priority: high**, and it blocks the phase (a) exit gate rather than any code. Related to M3
(ground-truth expansion), which is the general form of the same problem.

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
| C13 | `find_spoil` recomputes a full-tile `local_relief` per candidate, so a tile with N candidates runs N identical Gaussians. Measured on a 2000x2000 tile (1 km² at 0.5 m) with 81 candidates: `find_depressions` 0.85 s against `find_spoil` 9.75 s — 92% of the two — at 0.12 s per call. Across ~3,000 tiles at that density, ~8.8 h of detect compute, of which ~8.0 h is this. Real terrain will exceed 81 candidates/km² | Compute the LRM once per tile and pass it in. No result changes — the recomputed array is identical on every call. Chosen against at the time because it changes `find_spoil`'s signature and the self-contained function is easier to test | **Before any batholith-wide run.** A blocker at that point, not a tuning item; at Devil's Head scale the bill is a few seconds |
| C14 | Tile identity comes from the TNM discovery service, never from a synthesised filename. The delivered LPC filename encoding was never verified: tile `48604345` is 8 digits where easting 486 km plus northing 4345 km concatenates to 7, so the mapping is not the obvious one and guessing it would produce URLs that 404 — or worse, resolve to the wrong tile | Verify the encoding against real delivered filenames and derive URLs arithmetically, as the tile *grid* already is. That removes the dependency on a discovery API observed returning empty HTTP 200 for a bbox that had answered twenty minutes earlier | If TNM outages start blocking work. The empty-200 guard turns an outage into a loud failure rather than a silent one, so the current cost is lost time, not wrong answers |
| C15 | `roads.py` verifies only that the bbox filter **was applied**, within a 1° overhang allowance — not that the returned geometry is contained. An `esriSpatialRelIntersects` query returns a boundary-straddling road in full, so containment fires on correct data: measured 967 of 24,980 vertices outside a real 0.5° query, across 10 straddling features | A per-feature geometry intersection test: assert each returned feature actually intersects the requested box, rather than bounding the whole response. Catches a shifted region, which the extent check cannot | If any service is suspected of returning a *shifted* region rather than an unfiltered one. The current check is sized against the unfiltered-national failure (~85 km against a continental span) and is blind to a small systematic offset |
| C16 | The delivered 1 m DEM declares **EPSG:26913** while the point cloud declares **EPSG:6342**, and the two are treated as interchangeable. Accepted because the installed pyproj has no NADCON5 grids, so it computes the NAD83(1986)→NAD83(2011) shift as exactly zero — measured 0.000 m at Topaz Point, and pinned by `test_the_two_nad83_realizations_agree_numerically_under_this_pyproj` | Install the NADCON5 grids and convert between the realizations explicitly, so the difference is applied rather than assumed absent | The pinning test failing — which is what a grid install or a pyproj upgrade would do — or any need for sub-metre *absolute* accuracy. Relative accuracy within one frame is unaffected, which is why detection is safe today |
| C17 | The corridor's road reach check measures only the **selected** path. `derive_corridor` takes the longest path when a route returns several, and warns if that path falls short of the requested half-length in either direction — but a route split into two limbs that each individually clear the half-length produces no warning, and the corridor is still derived from one of them. The path count is always printed, so the cue is visible on stderr, but nothing enforces it | Stitch the limbs into a single ordered polyline before measuring, so a split route is indistinguishable from an unsplit one | If USFS ever returns FSR 300 as more than one path in practice. It returns one today, so the gap is latent rather than active |
| C18 | `tnm.py`'s `_assert_geographic` raises `SourceUnavailable` for an extent whose values are present but out of range. The accurate type is `SuspiciousResponse` — the service answered, and the answer contradicts what was asked for — which is that exception's stated domain | Use `SuspiciousResponse` there, leaving `SourceUnavailable` for genuinely unreachable or unusable responses | Whenever `tnm.py` is next edited. Pure taxonomy: no behaviour changes, so it is not worth its own churn |

---

## Method improvements

Not concessions — places where the chosen approach can be measurably sharpened.

**M1. DTM generation tuned for microtopography preservation — the gate on M6, not an independent
improvement.** The spec says "run our own SMRF." The improvement is to treat filter choice as an
experiment: parameter-sweep SMRF against PMF and CSF, and score each on recovery of *known* pits.
This is the highest-leverage tuning in the project because every downstream stage inherits the DTM's
losses, and it is directly measurable rather than a matter of taste.

It is also the precondition on the pairing result. M6 measures both recall and specificity as
functions of DTM vertical noise, and **both** properties are conditional on the DTM actually
achieving ~5 cm: at sigma=0.05 m specificity is perfect and mean recall is 4.05/5, while by
sigma=0.10 m specificity is gone (30 false pairings in 120 trials) and mean recall is 2.45/5.
The D23 acquisition's *tested* vertical accuracy is NVA RMSEz 5.48 cm on the point cloud and 5.54 cm
on the DEM. Note the direction of the rounding: the sigma=0.05 m row is the one where specificity is
perfect, and the delivered product is already slightly worse than that row, on open ground, before
this project reclassifies it with SMRF under canopy. Treating "~5 cm" as the operating point sits on
the favourable side of a cliff whose other side is 30 false pairings in 120 trials. So M1 does not
merely improve the detector — it decides whether the M6 discrimination result holds at all. Treat it
as the phase (a) task that the exit-gate evidence rests on.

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

**M6. Mixed-scene discrimination measurement — specificity settled, recall conditional on M1.**
`tests/detect/test_discrimination.py`
built a synthetic 400x400 cell (0.5 m) scene with 5 planted workings (pit + 6 m-offset spoil mound,
volume-conserving) and 6 planted natural depressions (pit, no mound), on a gentle 0.08/0.04 m/m
plane. Pairing separated the two populations perfectly on the clean scene: all 5 workings paired,
all 6 naturals unpaired, and detection recovered exactly the 11 planted depressions with zero false
positives from the plane, the gradient, or Gaussian-ring artefacts around any pit. Getting there
required one config change: `spoil_search_radii` moved from 6.0 to 9.0 pit radii. The reason is that
`equivalent_diameter_m` measures *retained* depression size (`depression_depth` only fills to the
downhill spill point — see its docstring), and on this scene's slope a nominal 3 m pit retains a
footprint nearer 1.5 m across, shrinking the pit-radii unit the search annulus is expressed in. At
`spoil_search_radii=6.0` the search annulus fell short of the 6 m-offset spoil and **nothing** paired
at all, workings included — this is not a specificity result, since 6.0x never got the chance to
pair anything it shouldn't have. At 7.0x the annulus reaches the mound and pairs 5/5 workings on the
clean scene with 0 naturals. 9.0 was chosen over 7.0 not for clean-scene reach but for noise recall
(below) — 7.0-8.0 lose 2-4 of the 5 workings under 5 cm noise.

**The two halves of that result behave very differently under noise and must be stated separately.**
Reporting them as one number, hedged as a single figure, both understates the specificity and hides
where the fragility actually is.

*Specificity — strong, and stronger than a single-seed run shows.* At 5 cm noise (the D23
acquisition's tested vertical accuracy) there are **0 false pairings across 360 natural-depression
trials over 60 seeds**. Zero, not "few". No planted natural depression ever acquired a spoil mound.
The volume-ratio window is confirmed load-bearing in producing that: with the window opened to a
no-op, 3 of the 6 naturals falsely pair (below). Two border-artefact concerns were also closed by
measurement rather than argument — a lone natural pit placed at rows 5/10/15/20/30/40 of a tile came
back `unpaired` in every case (the volume-ratio window rejects the edge artefact), and featureless
planes at gradients 0.08 through 0.70 yield **0 depressions** in every case, because
`fill_depressions` seeds from the border and so an edge artefact cannot close into a depression at
all.

*Recall — the fragile half, and conditional on DTM quality.* Under 5 cm noise at a single seed
(`20260727`) all 5 workings paired, but one planted natural pit ((330, 60) in row/col) dropped below
`min_diameter_m`/`min_depth_m` and was lost entirely — not misclassified, just no candidate surviving
that pixel. Across seeds, recall does not hold unconditionally: a 13-seed sweep at the committed
`spoil_search_radii=9.0` fails `recalled >= 4` on 2 seeds (5 and 12, both recalling 3 of 5), and on
seed 12 the volume-ratio *floor* rejected a true spoil mound (ratio 0.171 < 0.3), so both the
aperture coupling (M7) and ordinary noise variance bite. Roughly 85% seed-robustness is the honest
figure — **and that hedge belongs to recall alone, not to the specificity result above.**

*Both halves are functions of DTM noise, and the cliff is between 5 and 10 cm.* Mean recall /
`recall >= 4` pass rate / false pairings, by noise sigma:

| Noise sigma | Mean recall (of 5) | `recall >= 4` seeds | False pairings |
| --- | --- | --- | --- |
| 0.05 m | 4.05 | 52 / 60 | **0 / 360** |
| 0.08 m | 2.85 | 5 / 20 | 5 / 120 |
| 0.10 m | 2.45 | 1 / 20 | 30 / 120 |
| 0.15 m | 1.95 | 0 / 20 | 51 / 120 |

Specificity is bulletproof at 5 cm and **gone by 10 cm**. That is why M1 (DTM tuning), not any
detector change, is the gate on this result.

*Provenance, and a caveat about it.* The committed suite pins this result at one seed and one sigma
(`test_discrimination.py`), which is deliberate — a deterministic test is what belongs in CI. Every
multi-seed, multi-sigma, timing, and edge-bias figure quoted in M6, M7, M8, G5, and C13 was measured
by sweep during development and recorded in the SDD ledger for the `terrain/detect` plan, which is
**not committed** (`.superpowers/` is gitignored). So these numbers are reproducible in principle and
not reproducible from this repository. Nobody should re-derive a threshold from them without re-running
the sweep. **The sweeps that carry exit-gate weight — the 60-seed specificity result and the
noise-sigma table — want a committed calibration script**, alongside the Devil's Head recall check
which is already specified as manually-run rather than CI. Trigger: before the phase (a) exit gate is
argued from these figures.

*Three residual caveats.* The residual risk sits in DTM quality and real-world shape variance rather
than in the algorithm. None is fatal, all three bound how far the numbers above generalize:

- (a) Every planted feature is a rotationally symmetric, volume-conserving paraboloid. A real spoil
  heap is asymmetric, may partly infill its own pit, and may be a crescent. Both the `[0.3, 4.0]`
  volume window and the closest-wins tie-break are tuned against idealized shapes.
- (b) The planted naturals are pits with **no mound at all** — the easy negative class. The hard
  negative, a treefall hollow with its root plate, is *known* to pair and is asserted as a known
  limit in `test_pairing.py`. The 0/360 specificity figure therefore excludes the hardest case.
- (c) `spoil_search_radii=9.0` sits on a measured `[8.25, 9.75]` plateau — narrow, not comfortable.
  See M7.

This also settles the question Task 8's review raised: whether `spoil_min_volume_ratio` /
`spoil_max_volume_ratio` ([0.3, 4.0]) does any real discriminating, or whether proximity and the
0.15 m height floor carry the separation alone. On the clean scene the window is inert — nothing
in this scene needs it, because every candidate mound is either the true spoil heap (measured at a
3.13x ratio at the committed `spoil_search_radii=9.0`, which — see M7 below — clips the mound before
summing its volume; the unclipped ratio is 3.835) or well outside the height floor. But with the
volume window opened to a no-op (`[0.0, 1e9]`) and 5 cm noise applied, 3 of the 6 natural depressions
falsely paired with noise-texture mounds at ratios 0.078-0.103 — heights (0.156-0.188 m) that clear
the 0.15 m floor and distances (1.7-6.6 m) inside the search annulus. Restoring the [0.3, 4.0] window
rejects all three. The volume window is load-bearing specifically as noise robustness, even though it
is inert on noise-free geometry — the Task 8 concern (the window is too wide to matter) is not
supported; the window matters exactly under the noisy conditions the detector will actually see.

**M7. `spoil_search_radii` is entangled with `spoil_max_volume_ratio` — decouple the volume aperture
from the search radius.** `find_spoil` builds its mound mask as `(lrm > height) & (distance_m <=
search_m)`: the search circle clips the mound *before* its volume is summed. `spoil_search_radii` is
therefore not only a search reach but also a volume aperture, entangling it with
`spoil_max_volume_ratio`. Measured on one unchanged mound, clean scene: at `spoil_search_radii` 7.0/
8.0/9.0 (committed)/10.0/≥11.0 the clipped volume ratio is 0.436/1.382/3.132/3.835/3.835 (saturated).
True spoil saturates at 3.835 against the 4.0 ceiling — a 4% margin. The coupling is non-monotone in
its failure mode: under noise at the calibrated window, radii 10.0 recalls only 3 of 5 workings and
radii ≥ 11.0 recalls **zero**, while a no-op volume window recalls 5 throughout every radius — proof
the collapse is the ceiling being crossed, not distance. `test_pairing_survives_realistic_dtm_noise`
passes only for radii in roughly [8.25, 9.75]: the committed value of 9.0 sits inside a narrow safe
window, not a comfortably wide one.

Better version: measure spoil volume over its own extent (e.g. the connected component of `lrm >
height` capped by a separate, larger radius, or an extent independent of `spoil_search_radii`
entirely) rather than over the search annulus used to find it, so search reach and volume aperture
stop moving together.

Trigger to revisit: before or during Devil's Head calibration, if `spoil_search_radii` needs to move
from 9.0 for a reason unrelated to volume (e.g. real spoil sitting further than 6 m from its pit) —
moving it will silently retune the volume aperture too. Also revisit if any real spoil mound's
measured ratio approaches the 4.0 ceiling, since the 4% clean-scene margin leaves little room.

**M8. Switching `gaussian_filter` from `mode="nearest"` to `mode="reflect"` — REFUTED. Do not make
this change.** A plausible
and wrong idea, recorded so the next reader who has it finds the measurement instead of repeating the
experiment. `local_relief` smooths with `mode="nearest"`, which replicates edge values and so produces
structured false hollows and mounds within ~2-3 sigma of a tile border. The natural inference is that
`mode="reflect"` would reduce that bias. **It makes it worse.** Measured edge bias on a 0.4 gradient:
`nearest` ±0.797 m, `reflect` ±1.498 m, `mirror` ±1.594 m. `nearest` is the best of the three by
roughly a factor of two, and the shipped choice is correct.

The border artefacts `mode="nearest"` does produce are real but harmless downstream, which was also
measured rather than argued — see M6 for the lone-pit-near-border and featureless-plane results. The
remaining border concern is not a filter-mode question at all; it is the overlap buffer, G5.

No better version and no trigger: this is a closed question, and reopening it costs measurement time
to arrive back at the committed value. It would only reopen if `local_relief` stopped being a Gaussian
high-pass — that is M2's business, and M2 would re-measure edge behaviour for whatever replaces it.

---

## Sequencing

**Phase (a), as specified** — plus G3 (blind-spot mapping) and M1 (DTM experiment), both of which need
the point cloud already in hand and would be wasteful to bolt on later, and G1 (`landstatus/`), built
against the small Devil's Head AOI where it is cheap to write and verifiable by eye. Note the
asymmetry recorded in the G1 spec: at phase (a) land status attributes targets *after* detection and
must not mask beforehand, because known workings inside closed ground are calibration ground truth.

M1 carries more weight than its position suggests: it is the gate on M6's discrimination result, so
the exit-gate evidence is only as good as the DTM the experiment settles on.

**Before any batholith-wide run** — G5 (overlap buffer sized from spoil search reach, with buffer
candidates deduplicated rather than dropped) and C13 (hoist `local_relief` out of `find_spoil`).
Neither is visible at Devil's Head scale: G5's failure mode is silent unpairing that only exists once
the AOI is tiled, and C13 costs seconds on one district against ~8.0 h across the batholith.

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
