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


def test_a_treefall_pit_and_its_root_plate_are_paired_and_this_is_a_known_limit():
    # A tipped-up root plate is a mound beside a hollow of conserved volume,
    # geometrically the same signature as a pit and its spoil. Pairing cannot
    # separate them; size and circularity filters and human review must.
    dem = _dig(flat((200, 200)), 0.5, (100, 100), diameter=2.0, depth=0.4)
    dem = add_mound(dem, 0.5, (100, 105), diameter=2.0, height=0.4)
    depression = find_depressions(dem, 0.5, DetectConfig())[0]
    assert find_spoil(dem, 0.5, depression, DetectConfig()) is not None
