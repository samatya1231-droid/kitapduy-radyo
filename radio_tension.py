"""Keep the aftermath of a disagreement local to the two people who heard it."""
import re

import radio_context
import radio_emotion
import radio_habits
import radio_impulse
import radio_memory
import radio_smalltalk
import radio_turns
from radio_reaction import plain

STYLE = "exchange-v1"
_MEMORY = {"memory", "previous_scene"}
_APOLOGY = re.compile(r"(?:(?:cok|senden|sizden) )?ozur dilerim|kusura bakma(?:yin)?|"
                      r"(?:sana|size) haksizlik ettim|(?:seni|sizi) kirmak istemedim")
_ACCEPT = {"ozrunu kabul ediyorum", "ozrunuzu kabul ediyorum", "seni affediyorum",
           "sizi affediyorum", "baristik"}
_FORGIVE = {"sorun degil", "onemli degil", "olur boyle seyler", "unut gitsin"}
_REJECT = {"ozrunu kabul etmiyorum", "ozrunuzu kabul etmiyorum", "seni affetmiyorum",
           "sizi affetmiyorum", "bu konu kapanmadi"}
_BLOCK = re.compile(r"\b(?:fisild\w*|bagir\w*|haykir\w*|agla\w*|saka\w*|alay\w*|"
                    r"sesini degistir\w*|gerilimi birak|heyecanla|neseyle)\b")
_ROLES = {
    "anger": ("Öfkenin ardından", "Öfken ilk sözde sezilsin, cümleyi daha ölçülü bitir."),
    "defend": ("Savunmadan sonra", "İtirazının sertliği başta kalsın. Açıklarken yumuşa."),
    "flinch": ("Çekingenlik sürüyor", "Biraz incinmiş başla. Sözünü bitirirken güvenin geri gelsin."),
    "soothe": ("Yatıştırmayı sürdürüyor", "Sesini yükseltmeden güven vermeyi sürdür. Sonra rahatla."),
    "guarded": ("Temkinli karşılık", "Hâlâ temkinlisin. Son sözü biraz daha rahat söyle."),
}


def _actor(line):
    return line.get("speaker"), line.get("character")


def _outburst(beat, line):
    return (beat and beat["emotion"] == "anger" and beat["source"] in ("script", "direction")
            and (beat["stage"] in ("begin", "rise", "peak")
                 or (beat["stage"] == "carry" and "!" in line["text"])))


def _statement(line):
    """Only complete direct statements can change both actors' relationship."""
    text = line["text"].strip()
    if any(c in text for c in "?…") or "..." in text or radio_impulse._QUOTE.search(text):
        return ""
    return plain(text)


class _Exchange:
    def __init__(self, origin, speaker, listener, kind):
        self.origin = origin
        self.roles = {speaker: "anger", listener: kind}
        self.turns = {key: 0 for key in self.roles}
        self.last = {speaker: origin, listener: origin+1}
        self.apology = None
        self.ease = .68 if kind == "soothe" else 1.

    def reply(self, key, number, *, apologizing=False, accepted=False, rejected=False):
        role = self.roles[key]
        count = self.turns[key]
        if count >= 3 and not (apologizing or accepted or rejected):
            return None
        self.turns[key] += 1
        previous, self.last[key] = self.last[key], number
        label, cue = _ROLES[role]
        strength = (.86, .52, .24)[min(count, 2)] * self.ease
        phase = "carry"
        if accepted:
            label, cue = "Barışma", "Gerginliği bırak. Son sözünde rahatladığın duyulsun."
            strength, phase = .25, "accepted"
        elif rejected:
            label, cue = "Özrü reddetti", "Kırgınlığını saklama. Kararını sakin ama kesin söyle."
            strength, phase = .82, "rejected"
        elif apologizing:
            self.apology, self.ease = key, min(self.ease, .50)
            label, cue = "Özür", "Sertliği bırak. Özrünü karşındakinin cevabını bekleyerek bitir."
            strength, phase = min(strength, .45), "apology"
        elif self.apology and self.apology != key and strength > .30:
            label, cue = "Özrü duydu", "Özrü duyunca yumuşa. Kırgınlığın hafifçe sezilsin."
            phase = "heard_apology"
        elif strength <= .30:
            label, cue = "Gerilim dağılıyor", "İlk sözde hafif bir iz kalsın, doğal ritmine dön."
        elif count or self.ease < 1:
            label, cue = "Gerilim azalıyor", "Gerilimi biraz bırak. Son söz daha rahat gelsin."
        beat = {"emotion": "tension", "source": "exchange", "stage": "release" if accepted else "carry",
                "origin": self.origin, "role": role, "phase": phase, "replies": count+1,
                "strength": round(strength, 2), "description": label, "direction": cue}
        if previous < number:
            beat["from_line"] = previous
        return beat


def plan(script):
    """Overlay replies after the initial reaction. Keep original anger out of later, unrelated lines."""
    frames = radio_context.frames(script)
    prior_scene = previous = exchange = None
    managed = set()
    settled = set()
    fade = (script.get("memory_style") == radio_memory.STYLE and
            script.get("scene_emotion_style") == radio_memory.SCENE_STYLE)
    number = aside = 0
    for scene, beats in zip(script["scenes"], radio_emotion.arc(script), strict=True):
        speakers = {_actor(t) for t in scene["lines"] if t.get("speaker") != "N"
                    and t.get("perspective", "scene") == "scene"}
        if (not radio_emotion._linked_feeling(prior_scene, scene)
                or (fade and (radio_emotion._followup(scene)
                              or (exchange and speakers != exchange.roles.keys())))):
            exchange, previous, aside = None, None, 0
            managed.clear()
        prior_scene = scene
        for i, original in enumerate(scene["lines"]):
            number += 1
            line = dict(original, action_frame=next(frames))
            key, beat = _actor(line), beats[i]
            if radio_emotion._time_cut(line):
                exchange = previous = None
            if key[0] == "N" or line.get("perspective") == "narration":
                aside += len(line["text"].split())
                previous = None
                if aside > 20:
                    exchange = None
                continue
            aside = 0
            if not key[0] or line.get("perspective", "scene") != "scene" or line["action_frame"] == "reported":
                exchange = previous = None
                continue
            if exchange and (key not in exchange.roles or min(exchange.turns.values()) >= 3):
                exchange = None
            memory = (beat and beat["source"] in _MEMORY and not beat.get("unresolved")
                      and not beat.get("emotional_memory"))
            if (exchange and script.get("smalltalk_style") == radio_smalltalk.STYLE
                    and (line.get("checked_anger") or {}).get("origin") == exchange.origin
                    and beat and beat["emotion"] == "anger" and beat["stage"] == "carry"
                    and exchange.roles[key] == "anger" and not exchange.apology):
                # Heeding the partner's hurt is part of the same argument. Don't restart solo anger.
                exchange.reply(key, number)
                previous = line, beat
                continue
            if (exchange and memory and line.get("undertone") == "anger" and beat["stage"] == "held"
                    and exchange.roles[key] == "anger" and not exchange.apology):
                # Advance the quarrel once, but play the actor's attempt to hide it.
                exchange.reply(key, number)
                previous = line, beat
                continue
            if not memory:
                managed.discard(key)
                settled.discard(key)
            elif (key in managed or key in settled) and beat["emotion"] == "anger":
                # The two-person curve replaces the older one-person decay.
                beats[i] = beat = None
            before, heard = previous or (None, None)
            previous = line, beat
            starts = (before and _actor(before) != key and _outburst(heard, before)
                      and 0 <= (before.get("pause_ms") or 0) <= 400
                      and radio_impulse.addressed(before, line, script, len(speakers) == 2))
            if starts:
                kind = radio_impulse.choose(before, line, beat, script, pair=len(speakers) == 2, heard=heard)
                if kind not in radio_habits.CONFLICT.values():
                    kind = "anger" if _outburst(beat, line) else "guarded"
                exchange = _Exchange(number-1, _actor(before), key, kind)
                managed.add(_actor(before))
                if kind == "anger":
                    managed.add(key)
            if not exchange:
                continue
            text = _statement(line)
            addressed_apology = exchange.apology and exchange.apology != key
            accepted = text in _ACCEPT or (addressed_apology and text in _FORGIVE)
            rejected = addressed_apology and text in _REJECT
            apology = bool(_APOLOGY.fullmatch(text))
            if accepted or apology or rejected:
                if rejected:
                    exchange.roles[exchange.apology] = "guarded"
                    exchange.apology, exchange.ease = None, 1.
                    exchange.turns = {actor: 0 for actor in exchange.roles}
                if not line.get("emotion") and (not beat or memory):
                    beats[i] = exchange.reply(key, number, apologizing=apology, accepted=accepted, rejected=rejected)
                elif apology:
                    exchange.apology, exchange.ease = key, .50
                if accepted:
                    # The personal arc does not know the two actors reconciled.
                    # Don't revive its earlier anger on entry to another room.
                    if fade:
                        settled.update(exchange.roles)
                        if beats[i] and beats[i].get("phase") == "accepted":
                            beats[i]["reconciled"] = [name for _, name in exchange.roles if name]
                    exchange = None
                continue
            if line.get("emotion") in ("neutral", "relief") or (beat and beat["stage"] == "release"):
                exchange.turns[key] = 3
                continue
            if starts or (before and _actor(before) == key):
                continue
            # Never override an authored mood, a sustained concern, or a new event.
            if beat and (not memory or beat["emotion"] not in ("worry", "fear", "doubt", "resolve")):
                if not beat.get("unresolved"):
                    exchange.turns[key] = 3
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if (radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue)
                    or radio_impulse._PACE.search(cue) or _BLOCK.search(cue)
                    or radio_emotion.MASK.search(cue) or radio_impulse._QUOTE.search(line["text"])
                    or (before and before.get("pause_ms", 0) < 0)):
                continue
            beats[i] = exchange.reply(key, number) or beat
        yield beats
