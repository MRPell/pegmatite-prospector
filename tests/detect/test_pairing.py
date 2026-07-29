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
    assert spoil.distance_m > 1.0  # spoil is adjacent, not concentric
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


def test_a_mound_with_volume_ratio_above_maximum_is_not_paired():
    # A broad mound (d=8 m, h=0.8 m) near a small pit has LRM volume ~15 m³
    # versus pit volume ~3.5 m³ — ratio ~4.27, above spoil_max_volume_ratio=4.0.
    # It clears the height floor (max_h ~0.70 m) and sits inside the search
    # radius (~6 m vs search_m ~10.3 m), so height and proximity alone do not
    # discriminate. The volume ratio check must be what rejects it.
    dem = _dig(flat((300, 300)), 0.5, (150, 150), diameter=4.0, depth=0.6)
    dem = add_mound(dem, 0.5, (150, 162), diameter=8.0, height=0.8)  # 6 m east
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is None


def test_a_large_lone_pit_does_not_self_confirm_via_gaussian_ringing():
    # A Gaussian high-pass around a sharp depression leaves a positive ring just
    # outside the rim. For a 12 m / 1.0 m pit the ring's max_height is ~0.16 m
    # (above the 0.15 m floor) and sits ~6 m from the pit centre. Without a
    # minimum-distance gate that ring could self-confirm the pit as "excavated".
    # spoil_min_distance_radii rejects any mound centroid closer than 0.8 pit
    # radii; at this scale that is 0.8 * 5.33 = 4.3 m, clearing the ring at 6 m.
    # (At default config the ring's volume ratio is also far below
    # spoil_min_volume_ratio, so both guards agree — the distance floor adds
    # explicit invariant encoding as defence in depth.)
    dem = _dig(flat((400, 400)), 0.5, (200, 200), diameter=12.0, depth=1.0)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is None


def test_a_treefall_pit_and_its_root_plate_are_paired_and_this_is_a_known_limit():
    # A tipped-up root plate is a mound beside a hollow of conserved volume,
    # geometrically the same signature as a pit and its spoil. Pairing cannot
    # separate them; size and circularity filters and human review must.
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=2.0, depth=0.4)
    dem = add_mound(dem, 0.5, (100, 105), diameter=2.0, height=0.4)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is not None
