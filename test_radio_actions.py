import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import radio_actions as fx
import radio_chamber as music
from radio_studio import SR, find_speech_valleys, score


def setup(texts, seconds=6, **values):
    rows = []
    lines = [{"text": t} for t in texts]
    voice = np.zeros(len(lines) * seconds * SR, np.float32)
    for i in range(len(lines)):
        row = dict(scene=1, line=i + 1, before="none", after="none", during="none", music_cue="none",
                   start_frame=i * seconds * SR, end_frame=(i + 1) * seconds * SR,
                   start_ms=i * seconds * 1000, end_ms=(i + 1) * seconds * 1000, mode="scene")
        row.update(values)
        rows.append(row)
    fx.plan(rows, lines, voice, find_speech_valleys)
    return rows, lines, voice


def cues(rows):
    return [name for row in rows for name, _, _ in row.get("_actions", ())]


class SceneDetails(unittest.TestCase):
    def test_counted_knock_ends_between_action_and_result_only(self):
        sentence = "Kapıya üçüncü kez vurduğumda içeriden bir ses geldi."
        def plan(text=sentence, rest=True, **options):
            rows, lines, voice = setup([text], mode="narration", after="knock")
            row = rows[0]
            end = fx.words(text).index("vurdugumda") + len("vurdugumda")
            row["_clock"] = [(end-10, end, SR, 2*SR, "speech")]
            row.update(options)
            voice.fill(.08)
            if rest:
                voice[2*SR:2*SR+SR//2] = 0
            fx.plan(rows, lines, voice, find_speech_valleys)
            return row

        row = plan()
        self.assertTrue(row["_after"])
        self.assertEqual(cues([row]), ["door_soft"])
        self.assertAlmostEqual(row["_actions"][0][1]/SR, 2.012, delta=.02)
        raw = fx._sample("door_soft")
        original = raw.copy()
        taps = fx._quick_knocks(raw)
        for t in (0, .143, .316):
            self.assertGreater(np.max(abs(taps[round(t*SR):round((t+.08)*SR)])), .08)
        np.testing.assert_array_equal(original, raw)
        for other in (plan(rest=False), plan(action_frame="reported"), plan(mode="inner"),
                      plan(_directed_cues={"after"}), plan(_overlap=True), plan(space="telephone"),
                      plan(sentence[:-1] + " mi?"), plan(during="bell"), plan(_clock=[])):
            self.assertNotIn("_after", other)
            self.assertFalse(cues([other]))
            self.assertEqual(other["after"], "knock")

    def test_turkish_inflection_and_false_positives(self):
        for sentence in ("Gazeteyi elime alıp okudum.", "GAZETEYİ AÇTIM.", "Gazeteyi actigimda"):
            self.assertEqual(cues(setup([sentence])[0]), ["newsprint"])
        for sentence in ("Kapıya vurdum.", "Kapı çalındı.", "Kapıya vur!", "Kapıyı çaldım."):
            self.assertEqual(cues(setup([sentence])[0]), ["door_soft"])
        self.assertFalse(cues(setup(["Kapıya vurmadı.", "Kapıyı çaldı mı?", "Gazete nerede?",
                                     "Gazeteyi açmadım.", "Gazeteyi açtı mı?", "Gazeteyi okudum.", "Kapı açıktı."])[0]))

    def test_clues_and_memory_are_local(self):
        rows, _, _ = setup(["İlk iki vuruşun ardından, nedense hep bir üçüncüsünü bekledim.",
                            "Altını çizdim. Sonra bir daha çizdim.",
                            "Gazetenin o sayfasını çevirip bir kenara koydum.",
                            "Bu adı bir kenara yazdım.", "Kitaplar kaldırıma saçıldı."])
        self.assertEqual(cues(rows), ["pair", "third", "underline", "underline", "page_turn", "pencil", "volumes"])
        for r in rows:
            for _, t, _ in r["_actions"]:
                self.assertTrue(r["start_frame"] <= t <= r["end_frame"])
        self.assertEqual(cues(setup(["Şu kapıyı bir denesene.", "Yok, dönmüyor. İçeriden kilitlemiş."])[0]), ["latch"])
        self.assertFalse(cues(setup(["Yok, dönmüyor. İçeriden kilitlemiş."])[0]))

    def test_authored_effects_and_replacements(self):
        rows, _, _ = setup(["Ronald?", "Ronald!"], before="knock")
        self.assertEqual(cues(rows), ["door_soft", "door_urgent"])
        self.assertTrue(all(r["_before"] for r in rows))
        self.assertFalse(cues(setup(["Gazeteyi açtım."], during="page_single")[0]))
        self.assertTrue(setup(["Gazeteyi açtım."], before="paper")[0][0]["_before"])
        rows, _, voice = setup(["Kitaplar kaldırıma saçıldı."], after="pages_rapid")
        self.assertTrue(rows[0]["_after"])
        out, _, events = score(np.zeros((len(voice), 2), np.float32), rows, "kapali", "test", 0, voice)
        self.assertEqual([e.get("cue") for e in events], ["volumes"])
        self.assertTrue(.07 < np.max(abs(out)) < .55)
        self.assertLessEqual(events[0]["end_ms"], 6000)

    def test_missing_recording_leaves_the_script_cue(self):
        with patch.object(fx, "ROOT", Path("missing-test-folder")):
            rows, _, _ = setup(["Gazeteyi açtım."], before="paper")
        self.assertNotIn("_before", rows[0])
        self.assertEqual(rows[0]["before"], "paper")

    def test_speech_softens_hit_without_moving_it(self):
        rows, _, voice = setup(["Gazeteyi elime aldım."])
        def render(value):
            out = np.zeros((len(voice), 2), np.float32)
            events = []
            fx.mix_actions(out, voice + value, rows[0], "wood_room", 0, events)
            return np.max(abs(out)), events
        loud, positions = render(0)
        soft, shifted = render(.12)
        self.assertEqual(positions, shifted)
        self.assertTrue(.72 * loud < soft < .86 * loud)

    def test_door_request_and_scripted_reply_share_one_knock(self):
        rows, lines, voice = setup(["Kapıya vur!", "Girin."])
        rows[0].pop("_actions")
        rows[1]["before"] = "knock"
        fx.plan(rows, lines, voice, find_speech_valleys)
        self.assertEqual(cues(rows), ["door_soft"])
        self.assertTrue(rows[1]["_before"])

    def test_score_leaves_silence_and_respects_user_stems(self):
        rows, lines, voice = setup(["Bir ipucu.", "Hatırladım.", "Sus.", "Delil."], music_mode="none")
        rows[1]["music_cue"] = "theme_enter"
        rows[2]["music_cue"] = "cut_to_silence"
        music.mark(rows, lines)
        self.assertTrue(music.has_direction(rows))
        bus = np.zeros((len(voice), 2), np.float32)
        events = []
        music.arrange(bus, rows, 0, events)
        self.assertFalse(np.any(bus[:5 * SR]))
        self.assertTrue(np.any(bus[6 * SR:11 * SR]))
        self.assertFalse(np.any(bus[12 * SR:]))
        self.assertEqual([e["cue"] for e in events], ["theme_enter", "cut_to_silence"])
        with patch.object(Path, "exists", return_value=True):
            fresh, _, _ = setup(["Bir ipucu.", "Delil."])
            music.mark(fresh, lines[:2])
            self.assertFalse(music.has_direction(fresh))
