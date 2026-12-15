#!/usr/bin/env python3
"""Rotation, migration, and auto-growth checks. No Discord login and no network."""

import asyncio
import json
import os
import random
import unittest
from datetime import datetime

import ict_education_bot as bot
from ict_library import (
    MENTORSHIP_CATEGORY,
    choose_concept,
    footer_text,
    is_duplicate_title,
    load_static_concepts,
    migrate_used_indices,
    prepare_generated,
    validate_library,
)


class MemoryRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value):
        self.store[key] = value

    def delete(self, key):
        self.store.pop(key, None)

    def ping(self):
        return True


def sample_raw(title="🌊 A Fresh NQ Delivery Idea"):
    return {
        "title": title,
        "category": "Price Delivery",
        "definition": "A real ICT idea about how NQ delivers toward a draw after liquidity is taken, written as a complete sentence for the card.",
        "how_to_use": "Mark the draw first, wait for the sweep, and only then use the new array. If the draw is gone, the card is a pass.",
        "nq_tip": "On NQ, use this inside 9–11 AM ET only when the higher-timeframe gap agrees with the direction.",
        "timeframes": "5m · 15m",
        "type": "Framework",
        "source": "ICT Core Concepts",
    }


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.redis = MemoryRedis()
        bot._redis = self.redis
        os.environ.pop("GROQ_API_KEY", None)
        self.library = load_static_concepts()

    def test_library_validates(self):
        errors = validate_library(self.library)
        self.assertEqual(errors, [])
        self.assertGreaterEqual(len(self.library), 150)
        self.assertEqual(self.library[0]["id"], "c001")
        self.assertEqual(self.library[46]["id"], "c047")
        self.assertEqual(self.library[46]["title"], "📓 The Study Journal")
        self.assertTrue(all(concept.get("source") for concept in self.library[47:]))

    def test_migration_preserves_indices_and_is_idempotent(self):
        legacy = {"used_indices": [0, 2, 46, 99, -1], "last_post_date": "2026-12-01T18:00:00-05:00"}
        migrated = migrate_used_indices(legacy, self.library)
        self.assertEqual(migrated["used_ids"], ["c001", "c003", "c047"])
        self.assertEqual(migrated["used_indices"], [0, 2, 46, 99, -1])
        self.assertEqual(migrated["posted_count"], 5)
        self.assertTrue(migrated["indices_migrated"])
        again = migrate_used_indices(migrated, self.library)
        self.assertEqual(again["used_ids"], ["c001", "c003", "c047"])
        self.assertEqual(again["posted_count"], 5)

    def test_load_state_persists_migration_once(self):
        self.redis.set(bot.STATE_KEY, json.dumps({"used_indices": [1], "last_post_date": None}))
        state = bot.load_state()
        self.assertEqual(state["used_ids"], ["c002"])
        self.assertEqual(state["posted_count"], 1)
        saved = json.loads(self.redis.get(bot.STATE_KEY))
        self.assertEqual(saved["used_indices"], [1])
        bot.load_state()
        self.assertEqual(json.loads(self.redis.get(bot.STATE_KEY))["used_ids"], ["c002"])

    def test_mentorship_is_preferred(self):
        mentorship = [c for c in self.library if c["category"] == MENTORSHIP_CATEGORY]
        self.assertGreaterEqual(len(mentorship), 18)
        used = [c["id"] for c in self.library if c["category"] != MENTORSHIP_CATEGORY]
        used += [c["id"] for c in mentorship[:-1]]
        only = mentorship[-1]
        for _ in range(15):
            choice = choose_concept(self.library, used, random.Random(0))
            self.assertEqual(choice["id"], only["id"])

    def test_footer_is_a_running_count(self):
        text = footer_text(12)
        self.assertIn("Concept 12", text)
        self.assertNotIn("/", text)
        self.assertNotIn("47", text)
        embed = bot.build_embed(self.library[0], 12, now=datetime(2026, 12, 15))
        self.assertEqual(embed["footer"]["text"], text)
        self.assertLessEqual(len(embed["title"]), 256)
        for field in embed["fields"]:
            self.assertLessEqual(len(field["value"]), 1024)

    def test_does_not_recycle_while_any_remain(self):
        state = {
            "used_ids": [c["id"] for c in self.library[:-1]],
            "used_indices": [],
            "posted_count": 10,
            "indices_migrated": True,
            "last_post_date": None,
        }
        self.redis.set(bot.STATE_KEY, json.dumps(state))
        concept, count = bot.take_next_concept()
        self.assertEqual(concept["id"], self.library[-1]["id"])
        self.assertEqual(count, 11)
        saved = json.loads(self.redis.get(bot.STATE_KEY))
        self.assertEqual(saved.get("recycle_count", 0), 0)
        self.assertIn(self.library[-1]["id"], saved["used_ids"])

    def test_recycle_is_last_resort(self):
        state = {
            "used_ids": [c["id"] for c in self.library],
            "used_indices": list(range(47)),
            "posted_count": 165,
            "indices_migrated": True,
            "last_post_date": None,
        }
        self.redis.set(bot.STATE_KEY, json.dumps(state))
        concept, count = bot.take_next_concept()
        saved = json.loads(self.redis.get(bot.STATE_KEY))
        self.assertEqual(saved["recycle_count"], 1)
        self.assertEqual(count, 166)
        self.assertEqual(saved["used_ids"], [concept["id"]])
        self.assertNotIn("/", footer_text(count))

    def test_duplicate_detection(self):
        titles = [c["title"] for c in self.library]
        self.assertTrue(is_duplicate_title("Fair Value Gap", titles))
        self.assertTrue(is_duplicate_title("🕯️ fair value gap (fvg)", titles))
        self.assertFalse(is_duplicate_title("🌊 A Brand New Delivery Lens", titles))

    def test_prepare_generated_filters_dupes_and_lengths(self):
        raw = [
            sample_raw("🕯️ Fair Value Gap (FVG)"),
            sample_raw("The Market Maker Buy Model"),
            sample_raw(),
            {"title": "Hi", "category": "X", "definition": "short"},
        ]
        accepted, rejected, seq = prepare_generated(raw, self.library, 1)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["id"], "g0001")
        self.assertEqual(seq, 2)
        self.assertTrue(accepted[0]["source"])
        self.assertGreaterEqual(len(rejected), 2)
        # Near-copy of the buy model should not slip through.
        self.assertTrue(any("duplicate" in note for note in rejected))

    def test_missing_key_skips_growth(self):
        result = asyncio.run(bot.ensure_library_depth(reason="daily"))
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "no_key")
        self.assertIsNone(self.redis.get(bot.GENERATED_KEY))

    def test_growth_persists_and_is_preferred_after_static_is_spent(self):
        os.environ["GROQ_API_KEY"] = "test-key"
        state = {
            "used_ids": [c["id"] for c in self.library],
            "used_indices": [],
            "posted_count": 165,
            "indices_migrated": True,
        }
        self.redis.set(bot.STATE_KEY, json.dumps(state))

        async def fetch(payload):
            body = json.dumps({"choices": [{"message": {"content": json.dumps({"concepts": [sample_raw()]})}}]})
            return 200, body

        result = asyncio.run(bot.ensure_library_depth(reason="pre-post", fetch=fetch))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["added"], 1)
        stored = json.loads(self.redis.get(bot.GENERATED_KEY))
        self.assertEqual(stored[0]["id"], "g0001")
        # Restart: redis contents are the only copy, and the new id is unused.
        concept, count = bot.take_next_concept()
        self.assertEqual(concept["id"], "g0001")
        self.assertEqual(count, 166)
        saved = json.loads(self.redis.get(bot.STATE_KEY))
        self.assertEqual(saved.get("recycle_count", 0), 0)

    def test_reset_clears_rotation_and_keeps_generated(self):
        os.environ["GROQ_API_KEY"] = "test-key"
        self.redis.set(bot.GENERATED_KEY, json.dumps([sample_raw() | {"id": "g0003", "generated": True, "color": 1}]))
        self.redis.set(
            bot.STATE_KEY,
            json.dumps({"used_ids": ["c001"], "posted_count": 4, "indices_migrated": True, "next_gen_seq": 4}),
        )
        state = bot.load_state()
        fresh = {
            "used_ids": [],
            "used_indices": [],
            "posted_count": 0,
            "last_post_date": None,
            "indices_migrated": True,
            "next_gen_seq": state.get("next_gen_seq", 1),
        }
        bot.save_state(fresh)
        self.assertEqual(len(json.loads(self.redis.get(bot.GENERATED_KEY))), 1)
        self.assertEqual(bot.rotation_snapshot()["unused"], len(self.library) + 1)
        self.assertEqual(bot.rotation_snapshot()["posted_count"], 0)

    def test_startup_self_check(self):
        bot.startup_self_check()


if __name__ == "__main__":
    unittest.main()
