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
    # axis_minor_length / axis_major_length (second-moment axis ratio).  Used
    # instead of 4*pi*A/P^2 because perimeter-based circularity is unreliable
    # below ~8 cells across: at that scale it inverts (round pits score higher
    # than linear features, but only barely, and linear features can score
    # higher than round pits on noisy edges).  The axis ratio stays monotone:
    # 1.0 is isotropic (pit), values near 0 are linear (gully, drainage line).
    # 0.4 admits the moderately irregular outlines of real hand-dug pits while
    # rejecting the sub-0.2 ratios typical of drainage features.
    min_elongation: float = 0.4
    # Nobody hand-dug a prospect pit on ground steeper than this. Measured on
    # the hillside around the depression, never inside it: a hand-dug pit is
    # steep-sided by definition, so its own walls say nothing about whether the
    # ground was diggable.
    max_slope_deg: float = 35.0
    # Width of the ring outside the depression footprint over which ground slope
    # is averaged. Set at the upper end of the target pit diameter (1-2 m) so
    # the ring clears the pit's own rim while still describing the hillslope the
    # pit sits on rather than the regional trend. It does not clear the rim
    # entirely -- slope at the rim flares outward, so measured ground slope runs
    # a few degrees high beside a deep pit, which biases the filter toward
    # rejecting. Widening reduces that bias and blurs local slope together.
    slope_annulus_m: float = 2.0
    # Trend-removal radius handed to `local_relief`.
    smoothing_radius_m: float = 5.0
    # Spoil sits within this many pit radii of the pit centre. A miner threw
    # material clear of the hole and no further. `pit radii` here means the
    # *retained* radius from `equivalent_diameter_m`, which on sloping ground
    # is smaller than the true excavated radius -- `depression_depth` only
    # keeps fill below the downhill spill point (see its docstring), so a
    # 3 m pit on an 0.08/0.04 m/m grade measures nearer 1.5 m across (though
    # `min_depth_m` is a co-cause even on flat ground: a zero-slope pit still
    # measures 2.585 m of a nominal 3.0 m). The multiplier is set high enough
    # to still reach spoil thrown clear of the true excavation, not just the
    # retained footprint.
    #
    # WARNING -- this value is not only a search reach, it is also a volume
    # aperture: `find_spoil` clips the mound mask to `distance_m <= search_m`
    # before summing its volume, so raising or lowering this number retunes
    # `spoil_max_volume_ratio` too, silently. The measured true-spoil ratio
    # saturates near 3.8 (a 4% margin under the 4.0 ceiling) once the radius
    # is wide enough to stop clipping the mound. `test_pairing_survives_
    # realistic_dtm_noise` only passes for radii in roughly [8.25, 9.75] --
    # raising this further than the committed 9.0 makes noise recall *worse*,
    # not better, because the volume ceiling gets crossed. See roadmap M7.
    spoil_search_radii: float = 9.0
    # A mound below this height is ground texture, not a heap.
    spoil_min_height_m: float = 0.15
    # Spoil volume divided by excavated volume. Loose rock bulks up, and both
    # measurements are truncated by their thresholds, so the window is wide.
    spoil_min_volume_ratio: float = 0.3
    spoil_max_volume_ratio: float = 4.0
    # Spoil sits beside a pit, never concentric with it. A candidate centred on
    # the pit is an artefact, not a heap.
    # Defence-in-depth, not a fix for an observed failure: at default settings
    # the Gaussian ring around a 12 m / 1.0 m pit reaches 0.1624 m (above the
    # height floor) but fragments into small arcs whose volume ratios are ~0.006,
    # so the volume window already rejects it. This floor matters if
    # `smoothing_radius_m` is raised during calibration, which thickens the ring
    # and grows its volume.
    spoil_min_distance_radii: float = 0.8
    # QL1 specifies 8 pulses/m2 aggregate nominal density, but only a fraction
    # reaches the ground under ponderosa and Douglas-fir canopy, so the target
    # sits deliberately below spec.
    coverage_target_density: float = 4.0
    # Below this fraction of target density a negative detection result carries
    # no weight; the cell belongs on the "cannot see here" map rather than being
    # read as empty ground.
    blind_spot_threshold: float = 0.25
