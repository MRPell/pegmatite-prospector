# land status and collecting legality — design

**Date:** 2026-07-27
**Status:** approved, not yet implemented
**Closes:** roadmap gap G1
**Extends:** [2026-07-27-pegmatite-prospector-design.md](2026-07-27-pegmatite-prospector-design.md)

## Purpose

Represent whether a ranked target may legally be collected, so the register stops surfacing ground
that cannot be dug. Field trips are the scarcest resource in the system; a ranked list that spends
one on a private inholding or a wilderness area is worse than no list.

## The governing constraint: positional accuracy differs by layer

The roadmap framed G1 as "a hard filter applied before ranking." That framing conflates layers whose
geometries are not comparable, and acting on it directly would produce confidently wrong answers.

BLM distributes mining claims geocoded from legal land descriptions against the PLSS, not from
surveyed claim corners. BLM only requires that a claim be identified down to the affected quarter
section, and that is what the records reflect. A quarter section is 160 acres; a lode claim is 20.
The claim "polygon" is therefore a box up to eight times the size of the thing it represents, in an
unknown position within that box.

Ownership parcels and special-designation boundaries have no such problem — they are mapped
features.

| Layer | Positional accuracy | Force it can carry |
| --- | --- | --- |
| USFS surface ownership | parcel-accurate | reliable mask |
| Wilderness, RNAs, developed recreation sites, mineral withdrawals | polygon-accurate | reliable mask |
| BLM mining claims (active) | quarter section, ~160 acres | flag only, never a mask |

Collapsing all three into one boolean legal/illegal raster would be false precision of exactly the
kind the parent spec already refuses in its treatment of the phase (a) recall figure. Each layer
therefore applies with the force its geometry earns.

## Policy: exclude what can never be legal, annotate what needs permission

Two categories behave differently and must not share a mechanism.

Wilderness areas, Research Natural Areas, developed recreation sites, and land withdrawn from
mineral entry are closed with no permission mechanism available to a hobby collector. Nothing is
lost by removing them.

Private inholdings and active claims are different. Permission is obtainable — a landowner can be
asked, a claimant can be contacted. A target that would rank first but sits on a claim is
information, not noise. Masking it destroys that; annotating it preserves the option.

Pikes Peak itself is withdrawn from mineral entry, so this is not a hypothetical concern in this
area. The Pike–San Isabel publishes a rockhounding, prospecting, and fossil-hunting policy that is
the operative authority for what casual collecting permits on this forest.

## Architecture

A new top-level module, sibling to `evidence/`:

```
pegmatite_prospector/
  sources/      + usfs.py, blm_claims.py, withdrawals.py
  landstatus/   NEW — categorical land-status classification
  ...
```

`landstatus/` is deliberately **not** inside `evidence/`. Evidence layers produce normalized 0–1
rasters that are weighted and summed. Land status produces categorical classes that gate and sort.
Filing it under `evidence/` would invite a future contributor to give it a weight, which is the
specific error this design exists to prevent.

Per the parent spec, `sources/` remains the only layer that performs I/O. Each new adapter asserts
its CRS at the boundary and reprojects explicitly — these three adapters wrap six REST services, all
joining a project where silent CRS mismatch is already the named top risk.

### Source adapters

| Adapter | Service | Verified |
| --- | --- | --- |
| `sources/usfs.py` | `apps.fs.usda.gov/arcx/rest/services/EDW/EDW_SurfaceOwnership_01`, `EDW_BasicOwnership_01`, wilderness and special-interest management area layers | yes, endpoints live |
| `sources/blm_claims.py` | `gis.blm.gov/nlsdb/rest/services/HUB/BLM_Natl_MLRS_Mining_Claims_Not_Closed` | yes, endpoint live |
| `sources/withdrawals.py` | mineral withdrawal polygons | **no — see open research tasks** |

PAD-US (`EDW_PADUS_01`) is available and carries its own `Pub_Access` field with open / restricted /
closed / unknown values. It is not a drop-in. `Pub_Access` describes whether the public may enter a
place, not whether minerals may be collected there. Use it as a cross-check on ownership; never as
the source of truth for collecting legality.

## Classification

Every target receives one `collect_status`:

| Value | Meaning | Derived from |
| --- | --- | --- |
| `open` | NFS land under the Pike–San Isabel casual collecting policy, nothing else applying | USFS ownership |
| `permission_required` | Private inholding, state land, or a quarter section containing active claims | USFS surface ownership, BLM claims |
| `closed` | Wilderness, RNA, developed recreation site, withdrawn from mineral entry | USFS designations, withdrawals |
| `unknown` | No authoritative layer covers the location, or layers disagree | — |

Precedence on overlap: `closed` > `permission_required` > `open`. Absence of coverage yields
`unknown`, never `open`. The default fails safe.

Note the deliberate narrowness of `open`: it is defined by reference to the Pike–San Isabel policy
and therefore only ever applies to NFS surface. BLM-administered surface within the batholith also
permits casual collecting, but no adapter here covers BLM surface management, so it classifies
`unknown` rather than `open`. That is under-claiming, not a correctness error, and it is the right
direction to be wrong in. If `unknown` targets from BLM surface become common enough to matter, the
fix is a BLM surface management agency adapter, which is the same remedy recorded for concession
C11.

### Claims are attributed separately

Claims never set `collect_status = closed`. They write their own columns:

- `claim_flag` — boolean
- `claim_count` — active claims in the containing quarter section
- `claim_ids` — MLRS case identifiers, so a claimant can be looked up
- `claim_geom_note` — records that the geometry is quarter-section, not the claim footprint

A target in a claimed quarter section is classified `permission_required` with the caveat in its
note. The claim may cover 20 of those 160 acres. The honest statement is "verify," not "forbidden."

## Application points

The classifier runs at two stages, and the difference between them matters.

**Phase (a) — attribution only, after detection.** The mask must not run before detection during
Devil's Head calibration. The exit gate depends on recovering workings that are already known, and
some of those plausibly lie inside the Devil's Head Recreation Area. Masking closed ground before
the detector runs would delete ground truth and silently inflate the recall figure the gate rests
on. Calibration runs unmasked; land status is applied to the resulting targets.

**Phase (b) — attribution, plus tile gating.** At batholith scale the dissolved `closed` geometry
additionally prunes the tiling grid: tiles falling entirely inside closed ground are skipped. Here
it is a compute optimization across ~3,000 km², and there is no ground truth to protect.

Same classifier, two call sites, different stages.

## Ranking and ordering

Land status does not enter the prospectivity score. The register's default ranked layer sorts by
`(access_tier, score DESC)`:

| `access_tier` | `collect_status` |
| --- | --- |
| 0 | `open` |
| 1 | `permission_required` |
| 2 | `unknown` |

Targets classified `closed` remain in the GeoPackage — calibration needs them — but are excluded
from the default ranked layer rather than deleted.

Keeping legality out of the score is a deliberate choice against folding it in as a rank multiplier.
Concession C3 plans to eventually fit overlay weights to field-adjudicated outcomes. If legality
were multiplied into the score, a low score would become ambiguous between "bad geology" and "bad
land status," contaminating the signal that later fitting depends on. Sorting and scoring are
different jobs. Ordering delivers the same practical result without that cost.

## Caching and staleness

Land-status vectors are cached to disk as a GeoPackage snapshot carrying a `fetched_at` timestamp.

This does not contradict [ADR 0001](../../decisions/0001-stream-rather-than-store.md). That decision
concerns 1.1 TB of point cloud against ~13 GB of free disk. Ownership, designations, and claims for
the whole batholith are tens of megabytes, and re-querying six REST services on every run would be
both slower and less reproducible than a dated snapshot.

Staleness is a correctness issue for one layer only. Claims churn annually — maintenance filings are
due September 1 — so a claims snapshot older than 90 days raises a CLI warning. Ownership and
designation boundaries move on a timescale of years and need no such check. Stale data is never
used silently. Every target row carries the fetch date of the layer that classified it, so a
register row remains self-describing years after it was written.

## Authority

The output is decision support, not a legal determination, and the exported layers say so. The
quarter-section claim geometry alone guarantees the tool will be wrong about specific parcels.
Verification before digging is with the district ranger, BLM MLRS, and the county assessor. This is
recorded as a design property rather than a disclaimer, because the accuracy limits that make it
necessary are documented above and are not going to be engineered away.

## Testing

TDD against synthetic polygons and synthetic candidate points, requiring no data files — the same
posture the parent spec takes for `terrain/` and `detect/`:

- each class is assigned correctly from its own layer
- overlapping layers resolve by precedence: `closed` beats `permission_required` beats `open`
- a candidate inside a claimed quarter section is `permission_required`, never `closed`
- a candidate outside all coverage is `unknown`, never `open`
- the ranked layer groups by `access_tier`, then sorts by score within tier
- `closed` targets persist in the GeoPackage but are absent from the default ranked layer
- a snapshot older than the staleness threshold warns rather than passing silently

Source adapters are tested against recorded HTTP responses at the boundary only. Internal code is
never mocked.

## Implementation scoping

`landstatus/` and its three source adapters are added to the **phase (a)** implementation plan.
Building against the ~25–40 km² Devil's Head AOI is cheap and verifiable by eye against ground the
operator already knows, which proves the module before phase (b) needs it at batholith scale. Tile
gating is the only part deferred to phase (b), since it has no purpose at phase (a) extent.

## Open research tasks

1. **Confirm a machine-readable source for mineral withdrawals.** That Pikes Peak is withdrawn is
   documented in the Pike–San Isabel rockhounding policy, but no national withdrawals REST service
   has been verified. If none exists, the fallback is digitizing withdrawal boundaries for the AOI
   from Master Title Plats, and `closed` coverage is incomplete until that is resolved. Targets in
   affected areas classify `unknown` in the interim, which fails safe.
2. Read the Pike–San Isabel rockhounding, prospecting, and fossil-hunting policy in full and record
   any district-level restrictions it names, since `open` is defined by reference to it.
