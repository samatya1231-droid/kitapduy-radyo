import unittest
from copy import deepcopy

import radio_drama
import radio_quality


class AdaptationReview(unittest.TestCase):
    def test_complete_repetitions_and_sound_only_beats_without_removing_text(self):
        script = dict(scenes=[dict(lines=[
            dict(speaker="N", text="Kapı açıldı.", before="door_open"),
            dict(speaker="A", text="Ben burada tek başımayım."),
            dict(speaker="N", text="Ben burada tek başımayım.")]),
            dict(lines=[dict(speaker="A", perspective="narration", text="Telefon çaldı.", after="telephone"),
                        dict(speaker="N", text="Kapı açıldı. Annem geldi.", before="door_open"),
                        dict(speaker="N", text="Kapı açıldı mı?", before="door_open")])])
        original = deepcopy(script)
        result = radio_drama.adaptation(script)
        self.assertEqual(script, original)
        self.assertEqual([(n["line"], n["reason"]) for scene in result for n in scene["checks"]],
                         [(1, "audible_action"), (3, "same_words"), (4, "audible_action")])

    def test_long_narration_only_flagged_in_ensemble(self):
        scene = [dict(speaker="N", text="Uzun yol boyunca yürüdü. "*22),
                 dict(speaker="A", text="Orada mısın?")]
        self.assertFalse(radio_drama.adaptation(dict(scenes=[dict(lines=scene)]))[0]["checks"])
        scene.append(dict(speaker="B", text="Buradayım."))
        report, = radio_drama.adaptation(dict(scenes=[dict(lines=scene)]))
        self.assertEqual(report["checks"], [dict(line=1, reason="long_narration")])

    def test_review_links_to_actor_and_time_without_markup(self):
        clips = "".join(radio_quality.performance_clips([
            dict(start_ms=1500, end_ms=1900, listener_beat="catch", actor="<A>"),
            dict(start_ms=5500, end_ms=7800, cue="role_motif", actor="Yasemin")]))
        self.assertIn("&lt;A&gt;", clips)
        self.assertIn('data-start="100"', clips)
        self.assertIn("Yasemin · Karakterin müzik motifi", clips)
