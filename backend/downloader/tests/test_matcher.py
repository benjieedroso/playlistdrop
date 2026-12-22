from __future__ import annotations

from django.test import SimpleTestCase

from downloader.services.matcher import (
    build_search_query,
    candidate_from_search_entry,
    normalize_text,
    parse_search_results,
    rank_candidates,
    score_candidate,
)


def _track(**overrides):
    data = {
        "title": "Kill Me",
        "artists": ["Phoebe Bridgers"],
        "duration_ms": 281000,
    }
    data.update(overrides)
    return data


def _candidate(**overrides):
    data = {
        "id": "abc123",
        "title": "Phoebe Bridgers - Kill Me (Official Video)",
        "duration": 280.0,
        "channel": "Phoebe Bridgers",
        "url": "https://www.youtube.com/watch?v=abc123",
    }
    data.update(overrides)
    return data


class NormalizeAndQueryTests(SimpleTestCase):
    def test_normalize_text(self):
        self.assertEqual(normalize_text("Beyoncé & JAY-Z — Déjà Vu (Live!)"), "beyonce and jay z deja vu live")
        self.assertEqual(normalize_text(None), "")
        self.assertEqual(normalize_text("Don't Stop"), "dont stop")

    def test_build_search_query(self):
        self.assertEqual(
            build_search_query({"title": "Kill Me", "artists": ["Phoebe Bridgers"]}),
            "Phoebe Bridgers - Kill Me audio",
        )
        self.assertEqual(
            build_search_query({"title": "Kill Me", "artists": ["A", "B"]}),
            "A, B - Kill Me audio",
        )
        self.assertEqual(build_search_query({"title": "Kill Me", "artists": []}), "Kill Me audio")

    def test_parse_search_results_dedupes_and_converts(self):
        info = {
            "entries": [
                {"id": "a", "title": "  One  ", "duration": 100, "channel": "Ch"},
                {"id": "a", "title": "Duplicate", "duration": 100, "channel": "Ch"},
                {"id": "", "title": "No id"},
                {"id": "b", "title": "", "channel": "No title"},
                {"id": "c", "title": "Two", "duration_string": "3:25", "uploader": "Up"},
                "not-a-dict",
            ]
        }
        parsed = parse_search_results(info)
        self.assertEqual([item["id"] for item in parsed], ["a", "c"])
        self.assertEqual(parsed[0]["url"], "https://www.youtube.com/watch?v=a")
        self.assertEqual(parsed[1]["duration"], 205.0)
        self.assertEqual(parsed[1]["channel"], "Up")
        self.assertEqual(parse_search_results(None), [])

    def test_candidate_from_entry_rejects_bad_rows(self):
        self.assertIsNone(candidate_from_search_entry({"id": "x"}))
        self.assertIsNone(candidate_from_search_entry({"title": "x"}))
        self.assertIsNone(candidate_from_search_entry({}))


class ScoringTests(SimpleTestCase):
    def test_official_audio_beats_karaoke_and_cover(self):
        official = _candidate(id="good", title="Phoebe Bridgers - Kill Me (Official Audio)", channel="Phoebe Bridgers - Topic")
        karaoke = _candidate(id="karaoke", title="Kill Me (Karaoke Version) - Phoebe Bridgers", channel="Karaoke Hits")
        cover = _candidate(id="cover", title="Phoebe Bridgers - Kill Me (Cover)", channel="Random Covers")
        ranked = rank_candidates(_track(), [karaoke, cover, official])
        self.assertEqual(ranked[0]["id"], "good")
        self.assertGreater(ranked[0]["score"], ranked[1]["score"])

    def test_duration_mismatch_is_penalized(self):
        close = score_candidate(_track(), _candidate(duration=282.0))
        far = score_candidate(_track(), _candidate(duration=420.0))
        self.assertGreater(close, far + 8)

    def test_title_mismatch_scores_lower(self):
        match = score_candidate(_track(), _candidate(title="Phoebe Bridgers - Kill Me"))
        mismatch = score_candidate(_track(), _candidate(title="Completely Different Song", channel="Other"))
        self.assertGreater(match, mismatch)

    def test_empty_artist_list_does_not_crash(self):
        score = score_candidate(
            {"title": "Kill Me", "artists": [], "duration_ms": 0},
            {"title": "Kill Me", "channel": "", "duration": None},
        )
        self.assertGreater(score, 0)

    def test_remix_penalty_only_when_not_in_spotify_title(self):
        plain = score_candidate(_track(), _candidate(title="Phoebe Bridgers - Kill Me"))
        remix = score_candidate(_track(), _candidate(title="Phoebe Bridgers - Kill Me (Remix)"))
        self.assertGreater(plain, remix)
        wanted_remix = score_candidate(
            _track(title="Kill Me (Remix)"),
            _candidate(title="Phoebe Bridgers - Kill Me (Remix)"),
        )
        plain_for_remix = score_candidate(
            _track(title="Kill Me (Remix)"),
            _candidate(title="Phoebe Bridgers - Kill Me (Karaoke)"),
        )
        self.assertGreater(wanted_remix, plain_for_remix)

    def test_rank_candidates_keeps_best_and_drops_hopeless_alternatives(self):
        best = _candidate(id="best")
        awful = _candidate(
            id="awful",
            title="Karaoke Tribute Cover Instrumental",
            channel="Karaoke",
            duration=30.0,
        )
        ranked = rank_candidates(_track(), [awful, best], top_n=3)
        self.assertEqual(ranked[0]["id"], "best")
        self.assertTrue(all(item["score"] >= -1.5 for item in ranked[1:]))
        self.assertEqual(rank_candidates(_track(), []), [])

    def test_rank_candidates_top_n(self):
        candidates = [_candidate(id=str(index), title="Phoebe Bridgers - Kill Me", duration=280.0 + index) for index in range(5)]
        ranked = rank_candidates(_track(), candidates, top_n=2)
        self.assertLessEqual(len(ranked), 2)
