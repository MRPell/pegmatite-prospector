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
