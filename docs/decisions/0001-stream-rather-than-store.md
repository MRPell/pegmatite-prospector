# 0001 — Stream raster data; do not build a local archive

**Status:** accepted
**Date:** 2026-07-27

## Context

The area of interest is the Pikes Peak batholith (~3,000 km²). USGS 3DEP project
`CO_ArapahoRooseveltPikeNF_D23` (QL1, 0.5 m DEM GSD, collected 2023-07-26 → 2023-10-30)
covers the entire batholith, including every named miarolitic intrusive center.

Bulk acquisition is not viable:

| Product | Tiles over batholith bbox | Approx. volume |
| --- | --- | --- |
| Lidar point cloud (LAZ) | 9,188 | ~1.1 TB |
| Derived 1 m DEM (GeoTIFF) | 145 | ~25–30 GB |

The development machine has ~13 GB free of 460 GB. More could be freed, but consuming
the whole disk for a cache is not an acceptable trade.

## Decision

Batholith-wide analysis streams raster tiles over HTTP (GDAL `/vsicurl/`) and computes
derivatives windowed, persisting only compact vector outputs. No bulk raster archive.

Raw point-cloud download is confined to the Devil's Head calibration district
(~20–40 tiles, ~3–5 GB), where control over ground classification and DTM generation
is required and cannot be obtained from the delivered DEM.

## Consequences

- Storage stays in the low single-digit GB regardless of how much area is analyzed.
- The tool runs on an ordinary laptop rather than requiring a workstation.
- Recomputing a derivative means re-streaming its inputs. Iteration on batholith-wide
  layers is network-bound, not disk-bound.

## Revisit when

Re-streaming latency becomes the dominant cost of an analysis iteration, or evidence
from the Devil's Head calibration phase shows that detection requires point-cloud-derived
microtopography (rather than the delivered DEM) batholith-wide. Either would justify a
bounded local cache with eviction, or cloud compute.
