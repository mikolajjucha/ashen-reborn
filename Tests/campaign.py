"""CPU-only state and packet checks for Bridge/campaign.py."""
import importlib.util
import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
spec = importlib.util.spec_from_file_location("campaign", ROOT / "Bridge/campaign.py")
campaign_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(campaign_module)


def objects(x=0.0, extras=()):
    result = {
        1: (1, "player", [x, 0.0, 0.0], [0.0] * 3, [0.0] * 3, [0.0] * 3),
    }
    result.update(extras)
    return result


CAMERA = (10.0, 20.0, 30.0, 0.0, 45.0, 0.0)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.campaign = campaign_module.Campaign()
        self.now_ns = time.monotonic_ns()

    def event(self, line):
        self.now_ns += 1_000_000
        self.campaign.event(line, self.now_ns)

    def spawn(self, level=b"l00"):
        self.event(b"Loading game from SAVE r96guards")
        self.event(b"Spawn Server " + level)

    def packet(self, q=1, magic=b"RB01", camera=CAMERA, extra=(), camera_ns=None, now_ns=None):
        if camera_ns is None:
            camera_ns = self.now_ns + 1_000_000
        if now_ns is None:
            now_ns = camera_ns + 1_000_000
        return self.campaign.encode_live(
            now_ns, q, q * 16, objects(extras=extra), magic, camera, camera_ns, now_ns
        )

    def test_map_changes_and_f9_keep_sequence_across_generations(self):
        self.spawn(b"l00")
        first = self.packet(506)
        self.assertEqual(struct.unpack_from("<4sII", first), (b"AR04", 0, 1))
        self.assertEqual(first[12:16], b"AR03")

        self.spawn(b"l01_a")
        self.assertIsNone(self.packet(507, b"RB01"))
        chapter = self.packet(507, b"RB1A")
        self.assertEqual(struct.unpack_from("<4sII", chapter), (b"AR04", 1, 2))

        self.spawn(b"l00")  # models F9; q remains process-global
        self.assertIsNone(self.packet(104, camera_ns=self.now_ns + 1_000_000))
        returned = self.packet(508, b"RB01")
        self.assertEqual(struct.unpack_from("<4sII", returned), (b"AR04", 0, 3))

    def test_chapter_waits_for_nearby_first_camera_on_each_spawn(self):
        old = (2435, 2504, -5104, 0, 0, 0)
        eyes = (-1866, -5728, 163, 0, 90, 0)
        player = ((1, (1, "player", [-1866, -5728, 93], [0]*3, [-16, -16, 0], [16, 16, 72])),)
        self.spawn(b"l00")
        self.assertIsNotNone(self.packet(1, b"RB01", old, player))
        self.event(b"Spawn Server L01_A: [info_landmark_L00]")
        for q in (2, 3):
            self.now_ns += 2_000_000_000
            self.assertIsNone(self.packet(q, b"RB1A", old, player))
        self.assertIsNotNone(self.packet(3, b"RB1A", eyes, player))
        self.assertIsNotNone(self.packet(4, b"RB1A", old, player))  # cinematic
        self.spawn(b"l01_a")
        self.assertIsNone(self.packet(5, b"RB1A", old, player))
        self.assertIsNotNone(self.packet(6, b"RB1A", eyes, player))

    def test_waits_for_getpos_and_ignores_samples_during_loading(self):
        self.event(b"Spawn Server l00")
        self.assertIsNone(self.packet(1, camera=None))
        self.event(b"Loading game from SAVE r96guards")
        self.assertIsNone(self.packet(2))
        self.event(b"Spawn Server l00")
        self.assertIsNone(self.packet(3, camera=None))
        self.assertIsNone(self.packet(4, camera_ns=self.campaign.spawn_ns - 1))
        self.assertIsNotNone(self.packet(5))

    def test_rejects_stale_q_duplicates_and_foreign_map_magic(self):
        self.event(b"Spawn Server l00")
        self.assertIsNotNone(self.packet(50, b"RB01"))
        self.assertIsNone(self.packet(50, b"RB01"))
        self.assertIsNone(self.packet(49, b"RB01"))
        self.assertIsNone(self.packet(51, b"RB1A"))
        self.assertIsNotNone(self.packet(51, b"RB01"))

    def test_wraparound_accepts_new_uint32_sequence_and_rejects_old(self):
        self.event(b"Spawn Server l00")
        self.assertIsNotNone(self.packet(0xFFFFFFFE))
        self.assertIsNotNone(self.packet(0xFFFFFFFF))
        self.assertIsNotNone(self.packet(0))
        self.assertIsNotNone(self.packet(1))
        self.assertIsNone(self.packet(0xFFFFFFFF))
        self.assertIsNone(self.packet(1))  # duplicate

    def test_old_or_future_getpos_does_not_consume_sequence(self):
        self.event(b"Spawn Server l00")
        fresh_ns = self.now_ns + 1_000_000
        self.assertIsNone(self.packet(10, camera_ns=fresh_ns, now_ns=fresh_ns + 180_000_001))
        self.assertIsNone(self.packet(10, camera_ns=fresh_ns + 5_000_000, now_ns=fresh_ns))
        self.assertIsNotNone(self.packet(10, camera_ns=fresh_ns, now_ns=fresh_ns + 180_000_000))

    def test_attack_and_camera_state_do_not_cross_f9(self):
        self.event(b"Spawn Server l00")
        self.campaign.action(b"EV_ATTACK", self.now_ns)
        active = self.packet(100)
        active_pose = struct.unpack_from("<i", active, 12 + 52)[0]
        self.assertNotEqual(active_pose, campaign_module.select("Idle", 100 * 16 // 325))

        self.spawn(b"l00")
        fresh = self.packet(101)
        self.assertEqual(struct.unpack_from("<i", fresh, 12 + 52)[0], campaign_module.select("Idle", 101 * 16 // 325))

    def test_new_save_hides_hands_only_on_l00_and_rearms_after_f9(self):
        campaign = campaign_module.Campaign(new_save=True)
        self.campaign = campaign
        self.event(b"Loading game from SAVE new")
        self.event(b"Spawn Server l00")
        player_pos = [-647.0, -4100.87, 232.0]
        key = (22, "prop_physics", player_pos[:], [0.0] * 3, [0.0] * 3, [0.0] * 3)

        def keyed_packet(q, camera_pos=None):
            pos = player_pos if camera_pos is None else camera_pos
            sample = objects(extras=((22, key),))
            sample[1] = (1, "player", player_pos[:], [0.0] * 3, [-16.0] * 3, [16.0] * 3)
            now = self.now_ns + 1_000_000
            return self.campaign.encode_live(
                now, q, q * 16, sample, b"RB01", (*pos, 0.0, 0.0, 0.0), now, now
            )

        first = keyed_packet(1)
        first_flags = struct.unpack_from("<I", first, 12 + 60)[0]
        self.assertTrue(first_flags & (1 << 1))
        self.assertTrue(first_flags & (1 << 16))

        # Near misses are ignored, and the exact confirmation is one-shot.
        self.assertIsNone(self.campaign.console_input(b"input mm_player_inputs.ObjectiveDone(l00_obj_orb)"))
        self.assertIsNone(self.campaign.console_input(b"input : mm_player_inputs.ObjectiveDone(l00_obj_orb) "))
        self.assertEqual(self.campaign.console_input(b"input : mm_player_inputs.ObjectiveDone(l00_obj_orb)"), "key-collected")
        self.assertIsNone(self.campaign.console_input(b"input : mm_player_inputs.ObjectiveDone(l00_obj_orb)"))
        after_key = keyed_packet(2)
        self.assertFalse(struct.unpack_from("<I", after_key, 12 + 60)[0] & (1 << 16))

        self.assertIsNone(self.campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue( 1)"))
        self.assertTrue(struct.unpack_from("<I", keyed_packet(3), 12 + 60)[0] & (1 << 1))
        self.assertEqual(self.campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(1)"), "weapon-equipped")
        self.assertIsNone(self.campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(1)"))
        equipped = struct.unpack_from("<I", keyed_packet(4), 12 + 60)[0]
        self.assertFalse(equipped & (1 << 1))
        # The independent camera-distance hide bit survives equipment confirmation.
        detached = struct.unpack_from("<I", keyed_packet(5, (0.0, 0.0, 0.0)), 12 + 60)[0]
        self.assertTrue(detached & (1 << 1))
        self.assertEqual(self.campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(0)"), "weapon-sheathed")
        self.assertTrue(struct.unpack_from("<I", keyed_packet(6), 12 + 60)[0] & (1 << 1))

        self.event(b"Loading game from SAVE r96chapter")
        self.event(b"Spawn Server l01_a")
        chapter = self.packet(7, b"RB1A")
        self.assertEqual(struct.unpack_from("<i", chapter, 12 + 60)[0], 2)

        self.event(b"Loading game from SAVE new")  # F9 restart
        self.event(b"Spawn Server l00")
        restarted = keyed_packet(8)
        restarted_flags = struct.unpack_from("<I", restarted, 12 + 60)[0]
        self.assertTrue(restarted_flags & (1 << 1))
        self.assertTrue(restarted_flags & (1 << 16))
        self.assertFalse(self.campaign.weapon_equipped)
        self.assertFalse(self.campaign.key_collected)
        self.assertEqual(self.campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(1)"), "weapon-equipped")
        self.assertFalse(struct.unpack_from("<I", keyed_packet(9), 12 + 60)[0] & (1 << 1))

    def test_existing_saves_keep_their_lower_flag_behavior(self):
        self.spawn(b"l00")
        packet = self.packet(1)
        self.assertFalse(struct.unpack_from("<I", packet, 12 + 60)[0] & (1 << 1))

    def test_verified_shelf_restores_l00_objectives_until_source_equips_sword(self):
        campaign = campaign_module.Campaign(shelf_start=True)
        self.campaign = campaign
        self.event(b"Loading game from SAVE ashen_shelf")
        self.event(b"Spawn Server l00")
        self.assertTrue(campaign.unarmed_start)
        self.assertTrue(campaign.key_collected)
        self.assertTrue(campaign.chain_broken)

        key = (22, "prop_physics", [0.0] * 3, [0.0] * 3, [0.0] * 3, [0.0] * 3)
        first = self.packet(1, extra=((22, key),))
        flags = struct.unpack_from("<I", first, 12 + 60)[0]
        self.assertTrue(flags & (1 << 1))
        self.assertFalse(flags & (1 << 16))
        self.assertTrue(flags & (1 << 5))

        self.assertEqual(campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(1)"), "weapon-equipped")
        equipped = self.packet(2, extra=((22, key),))
        self.assertFalse(struct.unpack_from("<I", equipped, 12 + 60)[0] & (1 << 1))

        self.event(b"Loading game from SAVE r96chapter")
        self.event(b"Spawn Server l01_a")
        self.assertFalse(campaign.key_collected)
        self.assertFalse(campaign.chain_broken)
        self.assertFalse(campaign.unarmed_start)

    def test_shelf_start_is_inert_without_explicit_constructor_mode(self):
        self.event(b"Loading game from SAVE ashen_shelf")
        self.event(b"Spawn Server l00")
        self.assertFalse(self.campaign.unarmed_start)
        self.assertFalse(self.campaign.key_collected)
        self.assertFalse(self.campaign.chain_broken)

    def test_undead_start_hides_chest_sword_restores_progress_and_keeps_hands_visible(self):
        campaign = campaign_module.Campaign(undead_start=True)
        self.campaign = campaign
        self.event(b"Loading game from SAVE autosave")
        self.event(b"Spawn Server l00")
        self.assertFalse(campaign.unarmed_start)
        self.assertTrue(campaign.key_collected)
        self.assertTrue(campaign.chain_broken)
        self.assertTrue(campaign.weapon_equipped)
        self.assertFalse(campaign.chest.sword_enabled)

        player_pos = [1412.0, -1522.0, 58.0]
        key = (22, "prop_physics", player_pos[:], [0.0] * 3, [0.0] * 3, [0.0] * 3)
        lid = (504, "prop_door_free_rotating", [1412.26, -2236.16, 190.0], [0.0] * 3, [0.0] * 3, [0.0] * 3)
        chest_sword = (488, "weapon_arxsword", [1424.0, -2223.0, 182.0], [0.0] * 3, [0.0] * 3, [0.0] * 3)
        active_sword = (834, "weapon_arxsword", player_pos[:], [0.0] * 3, [0.0] * 3, [0.0] * 3)

        def encode_scene(q, camera_pos=None, include_lid=True):
            pos = player_pos if camera_pos is None else camera_pos
            extras = [(22, key), (111, chest_sword), (746, active_sword)]
            if include_lid:
                extras.append((110, lid))
            sample = objects(extras=tuple(extras))
            sample[1] = (1, "player", player_pos[:], [0.0] * 3, [-16.0] * 3, [16.0] * 3)
            now = self.now_ns + 1_000_000
            return self.campaign.encode_live(
                now, q, q * 16, sample, b"RB01", (*pos, 0.0, 0.0, 0.0), now, now
            )

        first = encode_scene(1)
        flags = struct.unpack_from("<I", first, 12 + 60)[0]
        self.assertFalse(flags & (1 << 1))
        self.assertTrue(flags & (1 << 5))
        self.assertFalse(flags & (1 << 16))
        ch_idx = first.index(b"CH01")
        self.assertEqual(struct.unpack_from("<I", first, ch_idx + 4)[0], 1)

        # Without lid, the chest sword alone must not emit CH01.
        no_lid = encode_scene(2, include_lid=False)
        self.assertNotIn(b"CH01", no_lid)

        # Detached camera still hides hands independently of weapon_equipped.
        detached = encode_scene(3, camera_pos=(0.0, 0.0, 0.0))
        self.assertTrue(struct.unpack_from("<I", detached, 12 + 60)[0] & (1 << 1))

        # Sheathe / re-equip works like post-equip state.
        self.assertEqual(campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(0)"), "weapon-sheathed")
        self.assertTrue(struct.unpack_from("<I", encode_scene(4), 12 + 60)[0] & (1 << 1))
        self.assertEqual(campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(1)"), "weapon-equipped")
        self.assertFalse(struct.unpack_from("<I", encode_scene(5), 12 + 60)[0] & (1 << 1))

        # Transition to L01_A clears L00 flags and emits no CH01.
        self.event(b"Loading game from SAVE r96chapter")
        self.event(b"Spawn Server l01_a")
        self.assertFalse(campaign.key_collected)
        self.assertFalse(campaign.chain_broken)
        self.assertFalse(campaign.weapon_equipped)
        self.assertFalse(campaign.unarmed_start)
        chapter = self.packet(6, b"RB1A")
        self.assertEqual(struct.unpack_from("<i", chapter, 12 + 60)[0], 2)
        self.assertNotIn(b"CH01", chapter)

        # Reloading L00 (with or without Loading line) restores undead_start state.
        self.event(b"Loading game from SAVE autosave")
        self.event(b"Spawn Server l00")
        self.assertFalse(campaign.chest.sword_enabled)
        self.assertTrue(campaign.weapon_equipped)
        reloaded = encode_scene(7)
        self.assertFalse(struct.unpack_from("<I", reloaded, 12 + 60)[0] & (1 << 1))
        self.assertEqual(struct.unpack_from("<I", reloaded, reloaded.index(b"CH01") + 4)[0], 1)

        self.assertEqual(campaign.console_input(b"input mm_player_inputs: SwordEquiped.SetValue(0)"), "weapon-sheathed")
        self.event(b"Spawn Server l00")
        self.assertFalse(campaign.chest.sword_enabled)
        self.assertTrue(campaign.weapon_equipped)
        direct_spawn = encode_scene(8)
        self.assertFalse(struct.unpack_from("<I", direct_spawn, 12 + 60)[0] & (1 << 1))
        self.assertEqual(struct.unpack_from("<I", direct_spawn, direct_spawn.index(b"CH01") + 4)[0], 1)

    def test_constructor_rejects_combined_start_modes(self):
        for kwargs in (
            {"new_save": True, "shelf_start": True},
            {"new_save": True, "undead_start": True},
            {"shelf_start": True, "undead_start": True},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    campaign_module.Campaign(**kwargs)

    def test_l01a_ar03_has_no_arena_flags_or_necro_guards(self):
        guard = (8, "npc_necro_guard", [1.0, 2.0, 3.0], [0.0] * 3, [0.0] * 3, [0.0] * 3)
        prop = (1, "prop_dynamic", [1.0, 2.0, 3.0], [0.0] * 3, [0.0] * 3, [0.0] * 3)
        self.event(b"Spawn Server l01_a")
        packet = self.packet(1, b"RB1A", extra=((326, prop), (12, guard)))
        self.assertIsNotNone(packet)
        ar03 = packet[12:]
        self.assertEqual(ar03[:4], b"AR03")
        count = struct.unpack_from("<I", ar03, 64)[0]
        self.assertEqual(count, 0)
        self.assertEqual(len(ar03), 68 + 24 * count)
        self.assertEqual(struct.unpack_from("<i", ar03, 60)[0], 2)
        self.assertEqual(struct.unpack_from("<i", ar03, 52)[0], campaign_module.select("Idle", 0))

    def test_bad_objects_and_nonfinite_camera_do_not_consume_sequence(self):
        self.event(b"Spawn Server l00")
        bad_objects = {2: (2, "prop_dynamic", [0.0] * 3, [0.0] * 3, [0.0] * 3, [0.0] * 3)}
        camera_ns = self.now_ns + 1_000_000
        self.assertIsNone(self.campaign.encode_live(
            1, 9, 0, bad_objects, b"RB01", CAMERA, camera_ns, camera_ns + 1_000_000
        ))
        self.assertIsNone(self.packet(9, camera=(0, 0, float("nan"), 0, 0, 0)))
        self.assertIsNotNone(self.packet(9))

    def test_landmark_spawn_requires_exact_map_token(self):
        self.event(b"Spawn Server L01_A: [info_landmark_L00]\r\n")
        self.assertIsNotNone(self.packet(1, b"RB1A"))
        for token in (b"L01_A_extra:", b"L01_A.bad", b"L01_A/other", b"L01_A:other", b"L01_A::", b""):
            with self.subTest(token=token):
                self.event(b"Spawn Server L01_A")
                self.event(b"Spawn Server " + token)
                self.assertFalse(self.campaign.ready)
                self.assertIsNone(self.packet(2, b"RB1A"))

    def test_unsupported_spawn_is_dropped(self):
        self.event(b"Spawn Server l02")
        self.assertIsNone(self.packet(1))


if __name__ == "__main__":
    unittest.main()
