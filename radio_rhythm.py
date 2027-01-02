"""Shape verified silent gaps between dialogue turns and transitions into narration."""
from bisect import bisect_right
from dataclasses import dataclass
import re

import numpy as np
import radio_address
import radio_privacy
import radio_attunement
import radio_joint
import radio_knowledge
import radio_genre
import radio_habits
import radio_hurt
import radio_face
import radio_preparation
import radio_silent
import radio_pickup
import radio_physical
import radio_perception
import radio_subtext
import radio_subtext_pairs
import radio_misread
import radio_cadence
import radio_completion
import radio_breath
import radio_listener
import radio_reply_mix
import radio_rejoin
import radio_pacing
import radio_disclosure
import radio_dialogue
import radio_exchange
import radio_impulse
import radio_outburst
import radio_interplay
import radio_smile
import radio_rethink
import radio_entry
import radio_endings
import radio_pause
import radio_breath_plan
import radio_startle
import radio_reassure
import radio_turns
import radio_reaction
import radio_sentence

from radio_reaction import PLAYS, RESPONSES, SHORT_REPLIES, classify, plain
from radio_score import SR
from radio_wordmarks import checked_frames, words as spoken_words

MS = SR // 1000


@dataclass(frozen=True)
class Gap:
    line: int
    response: str
    left: int
    right: int
    trim: int
    measured: bool = False
    rhythm: str = ""


def character_rhythm(script, prev, curr, answer, kind, left, right):
    """Only adjust ordinary dialogue with an intact quiet span, not a staged pause."""
    if (script.get("rhythm_style") != radio_habits.RHYTHM_STYLE
            or kind not in ("answer", "reply", "certain", "follow_up")
            or any(r.get("_intentional") or r.get("_projected") or r.get("space") == "telephone"
                   or r.get("physical_beat") or r.get("listening") or r.get("sound_reply")
                   or r.get("_keep_air") for r in (prev, curr))
            or (prev.get("_word_frames") and prev["start_frame"] + prev["_word_frames"][-1][1] > left)
            or (curr.get("_word_frames") and curr["start_frame"] + curr["_word_frames"][0][0] < right)):
        return ""
    actor = (script.get("cast") or {}).get(answer.get("speaker")) or {}
    if actor.get("name") != curr["name"]:
        return ""
    return radio_habits.rhythm(actor, answer, curr.get("acting")) or ""


def quiet_at(voice, start, end, boundary):
    """Find a contiguous, very quiet stretch at the change of speaker.

    A breath, consonant or click breaks the run. Never look past those to
    find a more convenient silence elsewhere inside the line.
    """
    step = 5 * MS
    a = max(start, boundary - SR)
    b = min(end, boundary + SR)
    n = (b-a)//step
    if n < 4:
        return None
    frames = voice[a:a+n*step].reshape(n, step)
    quiet = (np.mean(frames**2, axis=1) < 10**(-55/10)) & (np.max(abs(frames), axis=1) < .006)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(np.int8))).reshape(-1, 2)
    for i,j in edges:
        left, right = a+i*step, a+j*step
        # A breath can begin exactly on the split. Require measured silence
        # on both sides, not a quiet run that merely touches the boundary.
        if left+step <= boundary <= right-step and i and j < n:
            # Keep NumPy indices out of all downstream timeline arithmetic.
            return int(left), int(right)
    return None


def identify(rows, lines, voice, *, script=None):
    gaps = []
    radio_pickup.mark(script, rows)
    beats = [r.get("acting") for r in rows]
    radio_privacy.mark(script, lines, rows)
    actors = {}
    members = {}
    for index, (row, line) in enumerate(zip(rows, lines, strict=True)):
        if row["mode"] == "scene":
            if ((not index or rows[index-1]["scene"] != row["scene"])
                    and not row.get("_intentional") and not row.get("_overlap")
                    and row.get("space") != "telephone" and row.get("action_frame") != "reported"
                    and radio_subtext.reading(line, script or {}, beats[index], studio=True)):
                radio_subtext.mark(row, line, script)
            actors.setdefault(row["scene"], set()).add(row["name"])
            members.setdefault(row["scene"], set()).add(line.get("speaker"))
            if ((script or {}).get("knowledge_style") == radio_knowledge.STYLE
                    and (line.get("insight") or {}).get("kind") in radio_knowledge.READINGS):
                row["insight"] = dict(line["insight"])
            if ((script or {}).get("trust_style") == radio_address.TRUST_STYLE
                    and (line.get("trust") or {}).get("event")):
                row["trust_change"] = line["trust"]
    active = (script or {}).get("turn_style") == radio_exchange.STYLE
    if active:
        lines, replies, entries, hold = radio_exchange.score(lines, beats, script, rows)
    else:
        replies = radio_dialogue.plan(lines, beats, rows)
    for i in range(1, len(rows)):
        prev, curr = rows[i-1], rows[i]
        before, answer = lines[i-1], lines[i]
        if (curr.get("resumption") or curr.get("checked_anger") or curr.get("reply_preparation") or curr.get("face_reaction")
                or curr.get("averted_gaze")):
            # Preserve the deliberate handoff instead of rushing the response.
            continue
        if curr.get("reply_alignment") == "uncertain":
            # Neither edit this break nor apply the listener's emphasis to
            # what could still be the previous actor's voice.
            continue
        # A change of addressee needs a beat. Extend only real gaps between
        # separate takes, before ambience and motion have been mixed in.
        left, right = prev["end_frame"], curr["start_frame"]
        # Let the lack of an answer register before the next knock. Only use
        # silent space between independent recordings, never a shared breath.
        if (curr["before"] == "knock" and prev["scene"] == curr["scene"]
                and prev["mode"] == curr["mode"] == "scene" and prev["group"] != curr["group"]
                and prev["after"] == prev["during"] == "none" and right-left >= 60*MS
                and all(r.get("action_frame") != "reported" for r in (prev, curr))
                and re.search(r"\b(?:kilitli\w*|kilitlemis\w*|acilmiyor|cevap yok|ses yok|kimse acmadi)\b",
                              plain(before["text"]))
                and not before["text"].strip().endswith("?")):
            extra = 1630*MS - (right-left)
            if 80*MS < extra <= 850*MS and np.max(abs(voice[left:right]), initial=0.) < .0001:
                gaps.append(Gap(curr["line"], "suspense", left, right, -extra))
            continue
        # Keep an in-scene glance inside the question, not a narrator reset.
        # Only add air to measured silence. Never remove a performed pause.
        insert = curr.get("pickup") or prev.get("pickup")
        if (insert in radio_pickup.NOTES and (script or {}).get("pickup_style") == radio_pickup.STYLE
                and prev["group"] != curr["group"] and prev["scene"] == curr["scene"]):
            target = radio_pickup.NOTES[insert][2 if curr.get("pickup") else 3]
            extra = target*MS - (right-left)
            if (extra > 35*MS and right-left >= 60*MS
                    and np.max(abs(voice[left:right]), initial=0.) < .0001):
                gaps.append(Gap(curr["line"], "dialogue_insert", left, right, -extra))
            continue
        if (prev["mode"] == "scene" and curr["mode"] == "narration"
                and prev["group"] != curr["group"] and right-left >= 60*MS
                and curr["before"] == "none" and prev["during"] == "none"):
            target = 1150 if prev["name"] != curr["name"] else 740
            if prev["after"] in ("running", "stairs", "steps", "door_close", "outside_walk"):
                target = 2250
            elif before["text"].rstrip().endswith("!"):
                target = 1500
            extra = target*MS - (right-left)
            if extra > 80*MS and np.max(abs(voice[left:right]), initial=0.) < .0001:
                gaps.append(Gap(curr["line"], "narration", left, right, -extra))
            continue
        if (prev["scene"] != curr["scene"] or prev["name"] == curr["name"]
                or prev["mode"] != "scene" or curr["mode"] != "scene"
                or prev["end_frame"] > curr["start_frame"]
                or prev["after"] != "none" or curr["before"] != "none"
                or prev["during"] != "none" or curr["during"] != "none"
                or any(r.get("music_cue", "none") != "none" for r in (prev, curr))):
            continue
        pause = before.get("pause_ms")
        if ((script or {}).get("settle_style") == radio_reassure.SETTLE_STYLE
                and answer.get("sound_settle") in radio_reassure.AFTER and before.get("sound_support")
                and radio_reassure.handoff(rows, i)):
            # A continuing threat must not get the same beat as genuine relief.
            curr["_keep_air"] = True
            continue
        if curr.get("smile_reading") == "held":
            # Keep the small intake before the actor recovers.
            continue
        if (active and script.get("smile_exchange_style") == radio_smile.EXCHANGE_STYLE
                and curr.get("smile_exchange") in ("share", "banter")):
            # An answering smile is neither a challenge nor an interruption.
            # Only the stereo pass may adjust it, never the generic mono editor.
            curr["smile_timing"] = dict(kind=curr["smile_exchange"], status="protected")
            continue
        if curr.get("lingering"):
            # Keep this actor's natural timing. In particular a residual
            # ashamed tone should not trigger a second staged admission.
            continue
        if any((curr.get(key) or {}).get("from_line") == prev["line"] for key in ("heard_request", "tone_repair")):
            # Never hurry a hesitation with the generic 'interrupt' rule.
            # Only the stereo pass may shorten measured surplus silence.
            curr["_keep_air"] = True
            continue
        if (curr.get("acting") or {}).get("influence") or (curr.get("acting") or {}).get("smalltalk"):
            # Preserve the actor's recorded reply instead of adding a second onset reaction.
            curr["_keep_air"] = True
            continue
        if type(pause) is not int or (active and hold[i]) or curr.get("rethink") or curr.get("affection"):
            continue
        if pause < 0:
            if not active or not replies[i] or replies[i].kind != "finish":
                continue
            pause = 0
        # Leave physical business, e.g. trying the door handle, room to play.
        cue = radio_exchange.entry_cue(answer, plain(answer.get("direction", "")))
        if ("kolu yokla" in cue or ("kapi" in plain(before["text"]) and "dene" in plain(before["text"]))
                or radio_dialogue.waiting(cue)):
            continue
        reply = replies[i]
        if not reply and radio_turns.WAIT.search(cue):
            continue
        entrance = answer.get("_entrance") if active and entries[i] == "pickup" else None
        if entrance in radio_interplay.QUICK_MS:
            # Reserve this handoff even if the stereo/word checks later fail.
            # A generic one-channel trim must not take its place.
            curr["entrance"] = entrance
            curr["quick_entry"] = {"kind": entrance, "status": "protected"}
            if answer.get("_entry_window_ms"):
                curr["quick_entry"]["energized"] = True
            continue
        if entrance in radio_interplay.REST_MS or entrance == "stop":
            curr["entrance"] = entrance
        overlap = prev.get("_overlap") or curr.get("_overlap")
        if active and overlap:
            continue
        if active and radio_disclosure.reception(script, answer, beats[i]) and not (reply or entries[i]):
            # One measured silence in the stereo pass. The generic surprise
            # impulse otherwise occupies this same gap with its own timing.
            continue
        if reply and not curr.get("_overlap"):
            curr["exchange_from"] = rows[reply.start]["line"]
            curr["response"] = reply.kind
            if (reply.kind == "finish" and answer.get("_completion") in radio_completion.READINGS
                    and script.get("completion_style") in radio_completion.STYLES):
                # The stereo pass owns this boundary. A failed check must not
                # fall back to the generic one-channel trim.
                curr["completion"] = {"tone": answer["_completion"], "from_line": prev["line"]}
                continue
        if overlap:
            continue
        if entrance == "stop" or (reply and reply.kind in ("weigh", "hesitate")):
            # These turns get one edit at most, after checking both channels.
            # A failed check must not fall through to the generic gap editor.
            continue
        entry = entries[i] if active else (None if reply else radio_dialogue.entry(before, answer))
        intent = reply.kind if reply else radio_exchange.reaction(
            script or {}, before, answer, prev.get("acting"), curr.get("acting"))
        if entry in ("cut_in", "pickup"):
            intent = None
        direct = script and not any(r.get("_intentional") or r.get("action_frame") == "reported"
                                    or r.get("space") == "telephone" for r in (prev, curr))
        if direct:
            impulse = radio_impulse.choose(before, answer, beats[i], script, response=intent, entry=entry,
                                           heard=beats[i-1],
                                           pair=len(actors[curr["scene"]]) == 2)
            if impulse:
                curr["impulse"] = impulse
                intent = radio_impulse.RESPONSES.get(impulse, "retort")
                entry = None
                curr["_keep_air"] = True
        # A character can deny something now while describing an earlier action.
        # Only the vocal contour is live. The foley frame remains reported.
        denial = ((answer.get("concealment") or {}).get("played") and answer.get("action_frame") != "reported"
                  and prev.get("action_frame") != "reported" and not any(
                      r.get("_intentional") or r.get("space") == "telephone" for r in (prev, curr)))
        if (direct or denial) and not curr.get("impulse") and radio_subtext.reading(
                answer, script, beats[i], response=intent, entry=entry, studio=True):
            radio_subtext.mark(curr, answer, script)
            curr.pop("response", None)
            intent = None
        elif (radio_perception.linked(before, answer, prev, curr, direct)
              and not prev.get("impulse") and not curr.get("impulse") and not entry
              and radio_perception.reading(answer, script, studio=True) and answer["perception"]["source"] == prev["line"]):
            mark = answer["perception"]
            if mark["kind"] in radio_perception.CHALLENGES:
                delay = mark.get("delay")
                if delay not in (2, 4) or i <= delay:
                    continue
                setup = rows[i-delay].get("perception") or {}
                if (setup.get("kind") != mark["setup"] or not setup.get("played")
                        or setup.get("source") != mark["claim"] or rows[i-delay]["name"] != curr["name"]
                        or rows[i-delay]["scene"] != curr["scene"]):
                    continue
            # An aside before the hidden line can rule out a gap edit there, but the listener still heard it.
            curr["perception"] = dict(answer["perception"])
            curr["_keep_air"] = True
            curr.pop("response", None)
            curr.pop("exchange_from", None)
            reply = intent = None
            if curr["perception"]["kind"] in radio_perception.DOUBT_READINGS:
                # A neutral-sounding acknowledgement should never get the
                # generic quick reply trim as well as the listener's pause.
                continue
        # A personal remark replaces the normal familiar/formal reply. Only
        # the stereo listening pass may extend its recorded silence.
        personal = radio_listener.reading(script, answer) if direct else None
        if (personal in radio_listener.PERSONAL and entry in (None, "press") and not curr.get("impulse")
                and (not intent or (personal == "support" and intent == "steady"))):
            curr["_keep_air"] = True
            continue
        if intent:
            curr["response"] = intent
        if pause > 400:
            continue
        # A disclosed fact can concern a past action. Never play the action itself.
        hearing = (curr.get("insight", {}).get("source") == prev["line"]
                   and prev.get("insight", {}).get("kind") == "tell"
                   and not any(r.get("_intentional") or r.get("space") == "telephone" for r in (prev, curr)))
        shape = answer.get("reply_shape") if active and script.get("reply_style") == radio_reaction.REPLY_STYLE else None
        if not isinstance(shape, str) or shape not in radio_reaction.READINGS:
            shape = None
        attuned = shape in radio_reaction.ATTUNED
        if (direct or hearing) and not entry and not intent and not curr.get("subtext") and not curr.get("perception"):
            reading = radio_knowledge.reading(answer, script, beats[i])
            if reading and curr.get("insight"):
                curr["insight"]["active"] = True
                if reading.wait_ms > 0 and not radio_disclosure.reading(script, answer):
                    curr["_keep_air"] = True
            elif direct and not attuned and not curr.get("private_exchange"):
                address = radio_address.choose(before, answer, beats[i], script, members[curr["scene"]],
                                               heard=beats[i-1], studio=True)
                if address:
                    curr["address"] = address
        # Let the stereo pass decide this pause once. Never pre-trim a breath
        # or apply the generic discovery offset before the actor-specific one.
        if (active and not entry and not intent and not beats[i]
                and radio_disclosure.reading(script, answer)):
            continue
        if entry and not intent:
            curr["handoff"] = "pickup" if entry == "cut_in" else entry
        if shape in radio_reaction.ADAPTIVE:
            # One owner for this handoff. If we cannot separate the actors
            # on both channels, keep the recorded pause and the acting alone.
            if (script.get("attunement_style") == radio_attunement.DYNAMIC and direct
                    and not (entry or intent or beats[i] or curr.get("impulse"))
                    and not any(curr.get(k) for k in ("address", "insight", "subtext", "perception", "listening"))
                    and not any(r.get("_projected") or r.get("physical_beat") for r in (prev, curr))
                    and prev.get("space") == curr.get("space")
                    and classify(before, answer) in ("reply", "answer", "certain", "follow_up")):
                curr["partner_reply"] = {"kind": shape, "from_line": prev["line"]}
                curr["_keep_air"] = True
            continue
        boundary = (prev["end_frame"]+curr["start_frame"])//2
        span = quiet_at(voice, prev["start_frame"], curr["end_frame"], boundary)
        if span is None:
            continue
        left, right = span
        if (curr.get("address") or {}).get("hurt") and (
                any(r.get("boundary") == "tahmini" and not r.get("_word_frames") for r in (prev, curr))
                or (prev.get("_word_frames") and prev["start_frame"] + prev["_word_frames"][-1][1] > left)
                or (curr.get("_word_frames") and curr["start_frame"] + curr["_word_frames"][0][0] < right)):
            continue
        # Treat authored timing between independent takes as a lower bound.
        # Inside a joint take, timing is an estimate, not a hard splice point.
        kind = entry or classify(before, answer)
        target = radio_turns.GAPS[entry] if entry else RESPONSES[kind][0]
        if reply:
            target = PLAYS[reply.kind].wait_ms
        if intent:
            kind = intent
            target = PLAYS[intent].wait_ms if curr.get("impulse") else max(target, PLAYS[intent].wait_ms)
        observed = radio_cadence.target(kind, voice, left, right, prev, curr, before, answer)
        if observed:
            kind, target = observed
        if entrance in radio_interplay.REST_MS:
            # A short response can stay in its joint take. Shorten measured
            # quiet only, never a word or an uncertain speaker boundary.
            if ((prev.get("_word_frames") and prev["start_frame"] + prev["_word_frames"][-1][1] > left)
                    or (curr.get("_word_frames") and curr["start_frame"] + curr["_word_frames"][0][0] < right)):
                continue
            target = radio_interplay.REST_MS[entrance]
            if observed:
                target += max(-10, min(20, (observed[1]-140)//2))
            trim = min((right-left)-target*MS, 480*MS)
            if trim >= 40*MS and (not gaps or left > gaps[-1].right):
                gaps.append(Gap(curr["line"], entrance, left, right, trim, bool(observed)))
            continue
        if curr.get("impulse"):
            reply_style = radio_outburst.REPLIES.get(curr.get("outburst_reply"))
            if reply_style and reply_style.impulse == curr["impulse"]:
                # Retain the performed gap if the two voices cannot be separated
                # confidently or a timed consonant reaches into the quiet span.
                if (any(r.get("boundary") == "tahmini" for r in (prev, curr))
                        or (prev.get("_word_frames") and prev["start_frame"] + prev["_word_frames"][-1][1] > left)
                        or (curr.get("_word_frames") and curr["start_frame"] + curr["_word_frames"][0][0] < right)):
                    continue
                target = max(150, target + reply_style.offset_ms)
            # Preserve an actor's real hesitation. Don't stack dead air on
            # an existing pause or rush a considered reply to fit the grid.
            target += {"surprise": 75, "halting": 90, "sharp": -20, "rush": -25}.get(curr["impulse"], 0)
            if kind not in ("retort", "defend") and right-left >= target*MS:
                continue
        beat = beats[i] or {}
        settle = False
        if (beat.get("source") == "exchange" and not entry and not intent
                and kind in ("answer", "reply", "certain", "follow_up")
                and not any(r.get("_intentional") or r.get("space") == "telephone"
                            or r.get("action_frame") == "reported" for r in (prev, curr))):
            # Preserve some of the real pause. Only the first tense reply may
            # need extra room, never every turn in a back-and-forth.
            room = {"flinch": 255, "guarded": 205, "anger": 175, "defend": 135, "soothe": 110}
            target += round(room[beat["role"]] * beat["strength"])
            settle = (beat["phase"] == "carry" and beat["replies"] == 1 and beat["strength"] > .7
                      and beat["role"] in ("anger", "flinch", "guarded") and right-left < 325*MS
                      and kind != "certain")
        rhythm = ""
        masked = active and radio_habits.in_disguise(script, before, answer)
        if active and not (masked or attuned or entry or intent or settle or curr.get("impulse") or curr.get("address")
                           or curr.get("insight") or curr.get("subtext") or curr.get("perception")):
            rhythm = character_rhythm(script, prev, curr, answer, kind, left, right)
        if rhythm:
            target = max(175, min(525, target + radio_habits.RHYTHMS[rhythm][1]))
        elif active:
            if not masked:
                target = radio_exchange.timing(script, answer, kind, target)
            if kind in SHORT_REPLIES:
                pause = min(pause, PLAYS[kind].wait_ms)
        reply_room = 0
        # Turning to a third actor can change the delivery but not the previous actor's gap.
        address = curr.get("address")
        offset = 0
        body = curr.get("physical_beat")
        if body:
            # Leave a little of the actor's own pause. Never insert air or delay a cut-in.
            if not entry and not intent and not observed and kind in ("reply", "answer", "certain", "follow_up"):
                floor = radio_physical.performance(body).pause_ms
                if body.get("phase") == "settled":
                    # The final reply uses the actor's own cadence.
                    floor = target
                elif body["stage"] == "recovery":
                    floor = (floor + target)//2
                target = max(target, min(floor, (right-left)//MS))
        elif curr.get("perception") and kind in ("reply", "answer", "certain", "follow_up"):
            offset = radio_perception.READINGS[curr["perception"]["kind"]].wait_ms
        elif curr.get("subtext") and kind in ("reply", "answer", "certain", "follow_up"):
            if curr.get("hesitation_after"):
                # Keep the entrance natural. One hesitation inside the line
                # replaces the usual subtext delay before the reply.
                continue
            if (radio_subtext.mixed(curr["subtext"], curr.get("subtext_manner"))
                    and prev["group"] == curr["group"] and curr.get("boundary") == "tahmini"
                    and not (prev.get("_word_frames") and curr.get("_word_frames"))):
                # Keep the shared take's own timing when only the words,
                # not their speaker boundaries, have been verified.
                continue
            offset = radio_subtext.performance(curr["subtext"], curr.get("subtext_manner")).wait_ms
        elif address and address["reply"]:
            offset = radio_address.performance(address).wait_ms
        elif curr.get("insight", {}).get("active") and kind in ("reply", "answer", "certain", "follow_up"):
            offset = radio_knowledge.READINGS[curr["insight"]["kind"]].wait_ms
        elif (direct and not rhythm and not entry and not intent and not address and not observed
              and not shape
              and curr.get("scene_tone") in radio_genre.DIRECTIONS
              and kind in ("reply", "answer", "follow_up")
              and radio_genre.ordinary(answer, beats[i], answer.get("direction"))):
            offset = radio_genre.DIRECTIONS[curr["scene_tone"]].pause_ms
        if (shape and direct and not masked
                and not any(r.get("_projected") or r.get("_overlap") for r in (prev, curr))
                and not any(curr.get(k) for k in ("address", "insight", "subtext", "perception", "listening"))
                and not any((entry, intent, offset, body, settle, beat, curr.get("impulse")))
                and kind in ("reply", "answer", "certain", "follow_up")):
            # Use the actual gap only when neither word edge crosses it. The
            # existing mixer checks the other channel before committing edits.
            if (any(r["boundary"] == "tahmini" and not r.get("_word_frames") for r in (prev, curr))
                    or (prev.get("_word_frames") and prev["start_frame"] + prev["_word_frames"][-1][1] > left)
                    or (curr.get("_word_frames") and curr["start_frame"] + curr["_word_frames"][0][0] < right)):
                continue
            goal = radio_reaction.READINGS[shape].gap_ms
            # Retain some of the actor's own interval and measured cadence.
            target = round(.65*goal + .20*target + .15*min(600, (right-left)/MS))
            if attuned or shape in ("defer", "counter", "personal", "reveal"):
                reply_room = 125
            curr["reply_shape"] = shape
        if offset:
            target = max(150, target + offset)
        apology = prev.get("rethink") or {}
        if (apology.get("kind") in radio_rethink.APOLOGY_REPLIES and apology.get("listener") == curr["name"]
                and kind in ("reply", "answer", "certain", "follow_up") and not (entry or intent or reply)
                and (script or {}).get("dialogue_timing_style") == radio_rethink.TIMING_STYLE):
            # Let the emotional pass keep the performed pause if in doubt.
            continue
        if (apology.get("kind") in radio_rethink.APOLOGIES and apology.get("listener") == curr["name"]
                and kind in ("reply", "answer", "certain", "follow_up") and not (entry or intent or reply)
                and not any(r.get("action_frame") == "reported" or r.get("space") == "telephone"
                            or r.get("_intentional") or r.get("_overlap") for r in (prev, curr))):
            # Leave the wait unresolved. Only pad a measured, silent break
            # between independent takes. Keep the actors' own pause intact.
            extra = min(105*MS, 475*MS-(right-left))
            if (prev["group"] != curr["group"] and right-left >= 120*MS and extra >= 55*MS
                    and not any(curr.get(k) for k in ("insight", "subtext", "listening", "physical_beat"))
                    and not radio_turns.protected(before, answer)
                    and not (prev.get("_word_frames") and prev["start_frame"] + prev["_word_frames"][-1][1] > left)
                    and not (curr.get("_word_frames") and curr["start_frame"] + curr["_word_frames"][0][0] < right)
                    and prev.get("boundary") != "tahmini" and curr.get("boundary") != "tahmini"
                    and np.max(abs(voice[left:right])) < .0001 and (not gaps or left > gaps[-1].right)):
                gaps.append(Gap(curr["line"], "after_apology", left, right, -extra))
            continue
        if ((prev.get("rethink") or {}).get("kind") in radio_rethink.FAREWELLS
                and kind in ("reply", "answer", "certain", "follow_up") and not entry):
            # Preserve some of the actor's farewell. Don't manufacture a
            # second pause or edit a guessed break inside a shared take.
            if (prev["group"] == curr["group"] and curr.get("boundary") == "tahmini"
                    and not (prev.get("_word_frames") and curr.get("_word_frames"))):
                continue
            target = max(target, min(460, (right-left)//MS))
        if curr["boundary"] == "tahmini" and prev["group"] == curr["group"]:
            target = max(target, round((.30 if entry else .65)*pause))
        else:
            target = max(target, pause)
        extra_room = max(0, radio_habits.RHYTHMS[rhythm][1]) if rhythm else 0
        if settle or intent or offset > 0 or reply_room or extra_room or (observed and kind in radio_cadence.THINK):
            # An admission can need more time than a factual reply. Only
            # extend a real break. Check *both* sides so the insertion never
            # separates a consonant or an inhalation from the following word.
            wait = target if settle or offset or observed or active or curr.get("impulse") else PLAYS[intent].wait_ms
            cap = reply_room or extra_room or (offset if offset > 0 else (145 if settle else 350))
            extra = min(wait*MS-(right-left), cap*MS)
            mid = (left+right)//2
            if (extra >= (55 if offset or reply_room else 85)*MS and right-left >= 105*MS
                    and (not gaps or left > gaps[-1].right)
                    and np.max(abs(voice[mid-35*MS:mid+35*MS])) < .0001):
                gaps.append(Gap(curr["line"], "settle" if settle else kind, left, right, -extra, bool(observed), rhythm))
                continue
        limit = {"retort": 185, "defend": 150}.get(kind, 550 if entry else 440)
        # Leave the punchline some of its recorded air after a shared joke.
        # Only limit an existing cut. Never pad a quick comeback or slow a word.
        joke = prev.get("ensemble") or {}
        if (direct and kind in ("reply", "answer") and i >= 2
                and not (entry or intent or reply or shape or offset or body or observed or masked)
                and joke.get("action") == "tease" and joke.get("partner") == curr["name"]
                and joke.get("from_line") == rows[i-2]["line"]
                and (rows[i-2].get("ensemble") or {}).get("action") == "tease"
                and curr["name"] == rows[i-2]["name"] and prev["group"] == curr["group"]
                and prev.get("space") == curr.get("space")
                and not any(t.get("reply_alignment") == "uncertain" or t.get("_overlap")
                            or t.get("reaction") for t in (prev, curr))):
            target = max(target, min(535, (right-left)//MS))
        trim = min((right-left)-target*MS, limit*MS)
        if trim >= 90*MS and (not gaps or left > gaps[-1].right):
            gaps.append(Gap(curr["line"], kind, left, right, trim, bool(observed), rhythm))
    return gaps


def shorten(base, gaps):
    """Edit the middle only. Negative trims insert silence between takes."""
    out = np.empty((len(base)-sum(g.trim for g in gaps), 2), dtype=base.dtype)
    cursor = dest = 0
    fade = 6*MS
    fade_in = []
    weight = (.5-.5*np.cos(np.linspace(0, np.pi, fade)))[:, None]
    for gap in gaps:
        if gap.trim < 0:
            pos = (gap.left + gap.right)//2
            count = pos-cursor
            out[dest:dest+count] = base[cursor:pos]
            dest += count
            out[dest:dest-gap.trim] = 0
            if gap.response in radio_pause.TARGET or gap.response in ("sound_pause", "contact_pause", "hidden_pause", "hesitate",
                                                                      "breath_space", "self_edit", "phrase_rest",
                                                                      "considered_answer"):
                # Blend only residual noise well inside the measured silence.
                out[dest-fade:dest] *= 1-weight
                fade_in.append(dest-gap.trim)
            cursor, dest = pos, dest-gap.trim
            continue
        pos = (gap.left + gap.right - gap.trim - fade)//2
        n = pos-cursor
        out[dest:dest+n] = base[cursor:pos]
        dest += n
        skip = pos+gap.trim
        out[dest:dest+fade] = base[pos:pos+fade]*(1-weight) + base[skip:skip+fade]*weight
        cursor, dest = skip+fade, dest+fade
    out[dest:] = base[cursor:]
    for start in fade_in:
        out[start:start+fade] *= weight
    return out


def shared_quiet(base, prev, curr, mid, *, match_edges=False, aligned=False, clip_edges=False):
    """Only count the part of the pause that is quiet in both channels."""
    if (not aligned and prev["group"] == curr["group"] and any(r["boundary"] == "tahmini" and not r.get("_word_frames")
                                               for r in (prev, curr))):
        return None
    spans = [quiet_at(channel, prev["start_frame"], curr["end_frame"], mid) for channel in base.T]
    if not all(spans):
        return None
    if match_edges and any(abs(a-b) > 10*MS for a, b in zip(*spans, strict=True)):
        return None
    left, right = max(s[0] for s in spans), min(s[1] for s in spans)
    if clip_edges:
        # A 5 ms analysis window can straddle a word edge. Shrink the
        # measured silence to the word clock, never extend it into speech.
        if prev.get("_word_frames"):
            stop = prev["start_frame"] + prev["_word_frames"][-1][1]
            if left < stop <= left+5*MS:
                left = stop
        if curr.get("_word_frames"):
            start = curr["start_frame"] + curr["_word_frames"][0][0]
            if right-5*MS <= start < right:
                right = start
    if ((prev.get("_word_frames") and prev["start_frame"]+prev["_word_frames"][-1][1] > left)
            or (curr.get("_word_frames") and curr["start_frame"]+curr["_word_frames"][0][0] < right)):
        return None
    return left, right


def _timed_handoff(base, prev, row, lines):
    """Measure a turn boundary only between separate takes or timed words."""
    if any((t.get("boundary") not in ("tek", "ayrı") and not t.get("_word_frames"))
           or (t.get("_word_frames") is not None and not checked_frames(
               t["_word_frames"], len(spoken_words(line["text"]).split()), t["end_frame"]-t["start_frame"]))
           for t, line in zip((prev, row), lines, strict=True)):
        return None
    mid = (prev["end_frame"]+row["start_frame"])//2
    return shared_quiet(base, prev, row, mid, match_edges=True, clip_edges=bool(row.get("resumption")))


def _doubt_pauses(base, rows, lines, gaps):
    """Give an understated reply a little room only at a verified handoff."""
    for i, row in enumerate(rows[1:], 1):
        heard = row.get("perception") or {}
        note = radio_perception.DOUBT_READINGS.get(heard.get("kind"))
        if not note or not heard.get("played") or heard.get("source") != rows[i-1]["line"]:
            continue
        prev = rows[i-1]
        if (prev["scene"] != row["scene"] or prev.get("space") != row.get("space")
                or any(t.get(k) for t in (prev, row) for k in ("_overlap", "physical_beat", "_projected",
                                                               "sound_reply", "listening", "_sound_beat"))
                or any(t.get("reply_alignment") == "uncertain" for t in (prev, row))):
            continue
        span = _timed_handoff(base, prev, row, lines[i-1:i+1])
        if not span:
            continue
        left, right = span
        challenge = heard["kind"] in radio_perception.CHALLENGES
        extra = min(note.wait_ms*MS, (405 if challenge else 360)*MS-(right-left))
        if (extra >= 50*MS and right-left >= 135*MS and np.max(abs(base[left:right])) < .0001
                and all(right <= g.left or left >= g.right for g in gaps)):
            gaps.append(Gap(row["line"], "challenge" if challenge else "hidden_doubt", left, right, -extra))


def _rejoin(base, rows, lines, script, gaps):
    """Refine only the ordinary B → A gap in an A → B → A conversation."""
    for i in range(2, len(rows)):
        kind = radio_rejoin.reading(script, lines[i])
        if not kind:
            continue
        first, prev, row = chain = rows[i-2:i+1]
        if (len({r["scene"] for r in chain}) != 1 or first["name"] != row["name"]
                or prev["name"] == row["name"] or len({r.get("space") for r in chain}) != 1
                or first["end_frame"] > prev["start_frame"] or prev["end_frame"] > row["start_frame"]
                or any(r["mode"] != "scene" or r.get("_overlap") or r.get("_intentional")
                       or r.get("action_frame") == "reported" or r.get("space") == "telephone"
                       or r.get("_projected") or r.get("physical_beat") for r in chain)
                or any(row.get(k) for k in ("response", "handoff", "entrance", "impulse", "listening",
                                             "subtext", "perception", "insight", "_keep_air"))
                or (row.get("acting") or {}).get("source") == "exchange"
                or (row.get("address") and row["address"]["form"] != "samimi")):
            continue
        mid = (prev["end_frame"]+row["start_frame"])//2
        edit = next((g for g in gaps if g.left <= mid <= g.right), None)
        if edit and (edit.line != row["line"] or edit.response not in ("reply", "answer", "certain", "follow_up")):
            continue
        # A measured return replaces a generic pause. If we cannot safely
        # change it, leave the performance as recorded, including its breath.
        if edit:
            gaps.remove(edit)
        row["_keep_air"] = True
        span = shared_quiet(base, prev, row, mid)
        if not span:
            continue
        left, right = span
        if (not 105*MS <= right-left <= 800*MS or min(mid-left, right-mid) < 35*MS
                or any(left < g.right and right > g.left for g in gaps)):
            continue
        voice = base[:, 0]
        last, _ = radio_cadence._accents(voice[max(prev["start_frame"], left-2*SR):left][::-1])
        first_notes, firm = radio_cadence._accents(voice[right:min(row["end_frame"], right+SR)])
        if not last or not (first_notes or firm) or len(last)+len(first_notes) < 2:
            continue
        # The previous response may already have been tightened or given
        # extra thinking time. Use the interval the listener will hear.
        prior = (first["end_frame"]+prev["start_frame"])//2
        earlier = shared_quiet(base, first, prev, prior)
        previous_ms = None
        if earlier:
            prior_edit = next((g for g in gaps if g.left <= prior <= g.right), None)
            if not prior_edit or (earlier[0] <= prior_edit.left and prior_edit.right <= earlier[1]):
                change = prior_edit.trim if prior_edit else 0
                previous_ms = round((earlier[1]-earlier[0]-change)/MS)
        actor = (script.get("cast") or {}).get(lines[i]["speaker"]) or {}
        pace = (actor.get("speech") or {}).get("pace")
        target = radio_rejoin.target(kind, last[:4]+first_notes[:2], previous_ms, pace)
        target = max(target, lines[i-1]["pause_ms"])
        trim = max(-110*MS, min(300*MS, right-left-target*MS))
        # Leave real pauses after a short opening and avoid tiny adjustments.
        if (abs(trim) < 60*MS or (trim < 0 and radio_reply_mix._early_rest(base[row["start_frame"]:row["end_frame"]]))):
            trim = 0
        center = (left+right)//2
        radius = max(35*MS, trim//2+6*MS)
        if trim and np.max(abs(base[center-radius:center+radius])) >= .0001:
            trim = 0
        if trim:
            gaps.append(Gap(row["line"], "return_"+kind, left, right, trim))
        row["turn_return"] = {"kind": kind, "from_line": first["line"], "previous_ms": previous_ms,
                              "recorded_ms": round((right-left)/MS), "final_ms": round((right-left-trim)/MS)}


def _pace_exchange(base, rows, lines, script, gaps):
    """Replace a generic gap once, never compound an interruption or an acting pause."""
    for i in range(1, len(rows)):
        answer = lines[i]
        kind = radio_pacing.reading(script, answer)
        if not kind:
            continue
        prev, curr = rows[i-1:i+1]
        before = lines[i-1]
        info = curr["pace_turn"] = dict(answer["pace_turn"], status="directed")
        disclosure = kind in radio_disclosure.LABELS
        grave = radio_disclosure.grave(script, answer)
        reception = radio_disclosure.reception(script, answer, curr.get("acting"))
        if info.get("reaction") and (not reception or info.get("played") is False
                                     or any(r.get("reply_alignment") == "uncertain" for r in (prev, curr))
                                     or (prev["name"], curr["name"]) != (before.get("character"), answer.get("character"))
                                     or (answer.get("insight") or {}).get("source", prev["line"]) != prev["line"]):
            info.pop("reaction", None)
            continue
        if (prev["scene"] != curr["scene"] or prev["name"] == curr["name"]
                or prev.get("space") != curr.get("space") or prev["end_frame"] > curr["start_frame"]
                or radio_turns.protected(prev, curr) or radio_turns.protected(before, answer)
                or any(r["mode"] != "scene" or r.get("_overlap") or r.get("_intentional")
                       or r.get("space") == "telephone" or r.get("action_frame") == "reported"
                       or r.get("_projected") or r.get("physical_beat") for r in (prev, curr))
                or any(curr.get(k) for k in ("response", "handoff", "entrance", "impulse", "listening",
                                             "turn_return", "subtext", "perception", "_keep_air"))
                or (curr.get("acting") or {}).get("source") == "exchange"
                or (disclosure and curr.get("acting") and not reception)
                or (kind not in ("reveal", "admission") and curr.get("insight"))):
            continue
        mid = (prev["end_frame"]+curr["start_frame"])//2
        old = next((g for g in gaps if g.left <= mid <= g.right), None)
        if old and (old.line != curr["line"] or old.response not in ("answer", "reply", "certain", "follow_up")):
            continue
        info["status"] = "uncertain"
        span = shared_quiet(base, prev, curr, mid)
        if not span:
            # No generic trim through a marked word, breath or uncertain take boundary.
            if old:
                gaps.remove(old)
            continue
        left, right = span
        if (not 110*MS <= right-left <= (1500 if grave else 900)*MS or min(mid-left, right-mid) < 35*MS
                or (old and (old.left, old.right) != span)
                or any(g is not old and left < g.right and right > g.left for g in gaps)):
            continue
        # Respect the existing mix and the character's pace. Do not accelerate
        # an actor by resampling the voice or take time out of the previous word.
        recorded = right-left
        ordinary = recorded-(old.trim if old else 0)
        actor = (script.get("cast") or {}).get(answer["speaker"]) or {}
        pace = (actor.get("speech") or {}).get("pace")
        measured = radio_cadence.pulse_at(base[:, 0], left, right, prev, curr)
        if not measured:
            continue
        if disclosure:
            _, wait = radio_disclosure.performance(script, answer)
            goal = max(wait, before["pause_ms"], recorded/MS)
        else:
            goal = radio_pacing.target(kind, ordinary/MS, recorded/MS, before["pause_ms"], pace, measured[0])
        if kind == "reveal" or disclosure:
            if radio_reply_mix._early_rest(base[curr["start_frame"]:curr["end_frame"]]):
                goal = max(recorded, ordinary)/MS
                grave = False
            limit = 350 if grave else (90 if kind == "reflection" else 180)
            final = max(ordinary, min(round(goal*MS), recorded+limit*MS))
        else:
            # Never speed through a long, expressive pause, or undo a deliberate extension.
            if recorded > 780*MS or (old and old.trim < 0):
                continue
            final = min(ordinary, max(round(goal*MS), recorded-440*MS))
        trim = recorded-final
        if abs(final-ordinary) < 35*MS:
            final = ordinary
        elif trim:
            center = (left+right)//2
            radius = max(35*MS, trim//2+6*MS)
            if np.max(abs(base[center-radius:center+radius])) >= .0001:
                continue
        if final != ordinary:
            if old:
                gaps.remove(old)
            if trim:
                response = "pace_grave_admission" if grave else "pace_"+kind
                gaps.append(Gap(curr["line"], response, left, right, trim,
                                rhythm=old.rhythm if old else ""))
        info.update(status="changed" if final != ordinary else "kept",
                    ordinary_ms=round(ordinary/MS), final_ms=round(final/MS))
        if grave and final >= 350*MS:
            # Keep the exact quiet boundaries even if the performance already
            # has enough space. Other edits can precede this one in the scene.
            curr["_admission_window"] = (left, right)
            info["recorded_ms"] = round(recorded/MS)


def _timed_replies(base, rows, lines, script, gaps):
    """Measure both channels once for a supplied ending or a spontaneous entry."""
    for i in range(1, len(rows)):
        prev, row = rows[i-1:i+1]
        quick = row.get("quick_entry")
        smile = row.get("smile_timing")
        resumed = row.get("resumption")
        info = resumed or smile or quick or row.get("completion")
        if resumed and (quick or smile or row.get("completion") or prev["end_frame"] > row["start_frame"]
                        or any(t.get("reply_alignment") == "uncertain" or t.get("lingering")
                               or t.get("tone_repair") or t.get("_projected") for t in (prev, row))):
            continue
        if smile and (quick or row.get("completion") or any(
                t.get("reply_alignment") == "uncertain" or t.get("tone_repair") or t.get("lingering")
                or t.get("_projected") or t.get("sound_reply") for t in (prev, row))):
            continue
        if not info or info.get("status") == "overlap" or (quick and quick["kind"] == "cut"):
            continue
        info["status"] = "protected"
        if (prev["scene"] != row["scene"] or prev.get("space") != row.get("space")
                or any(t.get("_overlap") or t.get("_intentional") or t.get("_keep_air")
                       or t.get("physical_beat") or t.get("reaction") for t in (prev, row))):
            continue
        mid = (prev["end_frame"]+row["start_frame"])//2
        span = _timed_handoff(base, prev, row, lines[i-1:i+1])
        if not span:
            continue
        left, right = span
        length = right-left
        paired = (not smile and script.get("floor_style") == radio_interplay.FLOOR_STYLE
                  and (not quick or quick["kind"] in radio_interplay.RELEASE))
        if paired and any(t.get("reply_alignment") == "uncertain" or t.get("lingering")
                          or t.get("tone_repair") for t in (prev, row)):
            continue
        # A quiet consonant may occupy the edge of an otherwise empty gap.
        # Keep both outer margins intact. The whole editable core must be silent.
        margin = 20*MS if paired or resumed else 0
        if (not 65*MS <= length <= 720*MS or min(mid-left, right-mid) < 25*MS
                or np.max(np.abs(base[left+margin:right-margin])) >= .0001
                or any(g.left < right and g.right > left for g in gaps)
                or radio_breath.leading_air(base[row["start_frame"]:row["end_frame"]])):
            continue
        # Require genuine speech on each side, not an isolated click or a
        # faint breath splitting a longer silence into two shorter ones.
        edges = (base[max(prev["start_frame"], left-140*MS):left],
                 base[right:min(row["end_frame"], right+140*MS)])
        if any(len(edge) < 45*MS or np.any(np.mean(edge**2, axis=0) < .009**2) for edge in edges):
            continue
        measured = radio_cadence.pulse_at(base[:, 0], left, right, prev, row)
        actor = (script.get("cast") or {}).get(lines[i]["speaker"])
        pulse = measured[0] if measured else None
        if resumed:
            goal = radio_rejoin.resume_target(info, actor, pulse, lines[i-1]["pause_ms"])
            info.update(status="kept", recorded_ms=round(length/MS), target_ms=goal, final_ms=round(length/MS))
            shared = info["kind"] == radio_rejoin.SHARED
            if shared and info["role"] == "enter" and not any(t.get("floor_turn") for t in (prev, row)):
                prev["floor_turn"] = dict(kind="take_floor", role="leave", partner=row["line"])
                row["floor_turn"] = dict(kind="take_floor", role="enter", partner=prev["line"])
            # Do not fabricate overlap or stretch a word. Let a tightly played
            # return breathe a little, without erasing a deliberate quick pickup.
            limit = 500 if info["role"] in ("cut", "enter") else 360
            trim = min(limit*MS, length-goal*MS)
            if shared and info["role"] == "return" and length < (goal-55)*MS:
                # The actor has changed course after hearing the other person.
                # Give that answer a beat, without padding an already natural rest.
                trim = max(-150*MS, trim)
            elif info["role"] == "return" and length < 110*MS:
                trim = max(-80*MS, length-min(goal, 160)*MS)
            elif trim < 40*MS:
                continue
            event = ("shared_start_" if shared else "resume_") + info["role"]
            gaps.append(Gap(row["line"], event, left+margin, right-margin, trim, bool(measured)))
            info.update(status="adjusted", final_ms=round((length-trim)/MS))
            continue
        if smile:
            # Preserve the actor's comic pause. Only tighten surplus quiet, and
            # leave a held laugh or an intentionally long beat untouched.
            goal = radio_smile.target(smile["kind"], actor, pulse)
            info.update(status="kept", recorded_ms=round(length/MS), target_ms=goal)
            trim = min(110*MS, length-goal*MS)
            if length <= 540*MS and trim >= 40*MS:
                gaps.append(Gap(row["line"], "smile_"+smile["kind"], left, right, trim, bool(measured)))
                info.update(status="adjusted", final_ms=round((length-trim)/MS))
            continue
        anticipate = quick and script.get("anticipation_style") == radio_interplay.ANTICIPATION_STYLE
        goal = (radio_interplay.quick_target(quick["kind"], actor, pulse, anticipate=anticipate) if quick
                else radio_completion.target(info["tone"], actor, pulse))
        if quick and quick.get("energized") and prev.get("_word_frames") and row.get("_word_frames"):
            # A shared recording has no isolated voice stems. Only move silence.
            goal = max(100, goal-20)
        info.update(status="kept", recorded_ms=round(length/MS), target_ms=goal)
        if paired and not any(t.get("floor_turn") for t in (prev, row)):
            kind = quick["kind"] if quick else "finish"
            prev["floor_turn"] = dict(kind=kind, role="leave", partner=row["line"])
            row["floor_turn"] = dict(kind=kind, role="enter", partner=prev["line"])
        if measured:
            info["pulse_ms"] = round(measured[0])
        trim = min((420 if quick and not anticipate else 320)*MS, length-goal*MS)
        # Leave a natural short pickup alone unless it crowds both word edges.
        if (not quick or anticipate) and length < 100*MS:
            trim = length-100*MS
        elif trim < 35*MS:
            continue
        gaps.append(Gap(row["line"], quick["kind"] if quick else "finish",
                        left+margin, right-margin, trim, bool(measured)))
        info.update(status="adjusted", final_ms=round((length-trim)/MS))


def _emotional_beat(prev, curr):
    """Typical quiet in ms, before adapting to the actors' own accent rate."""
    repair = curr.get("tone_repair") or {}
    if repair.get("from_line") == prev["line"] and repair.get("kind") in radio_misread.READINGS:
        return "repair_"+repair["kind"], radio_misread.READINGS[repair["kind"]].rest_ms
    heard = curr.get("heard_request") or {}
    if heard.get("from_line") == prev["line"] and heard.get("kind") in radio_subtext_pairs.READINGS:
        return "subtext_"+heard["kind"], radio_subtext_pairs.READINGS[heard["kind"]].rest_ms
    now = curr.get("rethink") or {}
    prior = prev.get("rethink") or {}
    if now:
        if now.get("listener") != prev["name"]:
            return
        if now["kind"] in radio_rethink.APOLOGY_REPLIES and now.get("from_line") == prev["line"]:
            return "weigh_reply", 775 if now["kind"] == "torn_reply" else 720
        if now["kind"] in radio_rethink.APOLOGIES:
            return "offer_apology", 640
        if now["kind"] == "own_fault":
            return "admit_fault", 565
        return
    affection = curr.get("affection") or {}
    if affection.get("name") == prev["name"] and affection.get("moment") in ("mixed", "grievance", "missed"):
        return "reunion", {"mixed": 720, "grievance": 675, "missed": 565}[affection["moment"]]
    if prior.get("listener") == curr["name"]:
        if prior["kind"] in radio_rethink.APOLOGIES:
            return "hear_apology", 695
        if prior["kind"] in radio_rethink.APOLOGY_REPLIES and not curr.get("_keep_air"):
            return "give_time", 505


def _emotional_pauses(base, rows, lines, gaps):
    """Adjust a verified rest once. Preserve staging, breaths and short spontaneous reactions."""
    for i, curr in enumerate(rows[1:], 1):
        prev, before, answer = rows[i-1], lines[i-1], lines[i]
        check = curr.get("checked_anger")
        gaze = curr.get("averted_gaze")
        if check or gaze:
            if gaze and (gaze["listener"] != prev["name"] or prev["scene"] != curr["scene"]
                         or prev.get("space") != curr.get("space") or curr.get("reply_alignment") == "uncertain"
                         or any(r["mode"] != "scene" or r.get("action_frame") == "reported"
                                or any(r.get(k) for k in ("_intentional", "_overlap", "_projected", "physical_beat",
                                                          "listening", "sound_reply")) for r in (prev, curr))):
                continue
            if (prev["end_frame"] > curr["start_frame"] or before.get("pause_ms", 0) < 0
                    or radio_turns.protected(before, answer)
                    or radio_reply_mix._early_rest(base[curr["start_frame"]:curr["end_frame"]])):
                continue
            mid = (prev["end_frame"]+curr["start_frame"])//2
            quiet = shared_quiet(base, prev, curr, mid, match_edges=True)
            if quiet:
                left, right = quiet
                if gaze:
                    # Follow local speech tempo. Never shorten the actor's hesitation.
                    pulse = radio_cadence.pulse_at(base[:, 0], left, right, prev, curr)
                    center = radio_face.GAZES[gaze["reason"]].rest_ms
                    target = round(center + (.5*(pulse[0]-200) if pulse else 0))*MS
                    extra = min(130*MS, target-(right-left))
                    kind = "emotion_gaze_"+gaze["reason"]
                else:
                    target = radio_hurt.check_reading(check)[1]*MS
                    extra = min(145*MS, target-(right-left))
                    kind = "emotion_checked_anger"
                if (right-left >= 135*MS and extra >= 45*MS and np.max(abs(base[left:right])) < .001
                        and all(g.line != curr["line"] and (right <= g.left or left >= g.right) for g in gaps)):
                    gaps.append(Gap(curr["line"], kind, left, right, -extra))
            continue
        beat = _emotional_beat(prev, curr)
        if not beat:
            continue
        cue = plain(answer.get("direction", ""))
        if (prev["scene"] != curr["scene"] or prev["name"] == curr["name"]
                or prev["end_frame"] > curr["start_frame"] or prev.get("space") != curr.get("space")
                or curr.get("reply_alignment") == "uncertain" or before.get("pause_ms", 0) < 0
                or radio_turns.protected(before, answer)
                or any(pattern.search(cue) for pattern in (radio_turns.WAIT, radio_turns.CUT, radio_turns.FAST))
                or any(r["mode"] != "scene" or r.get("space") == "telephone" or r.get("action_frame") == "reported"
                       or (r.get("acting") or {}).get("stage") in ("held", "peak")
                       or (r.get("acting") or {}).get("influence")
                       or any(r.get(k) for k in ("_overlap", "_intentional", "_projected", "physical_beat",
                                                 "sound_reply", "listening")) for r in (prev, curr))
                or any(curr.get(k) for k in ("response", "entrance", "handoff", "impulse", "subtext", "insight"))):
            continue
        mid = (prev["end_frame"]+curr["start_frame"])//2
        quiet = shared_quiet(base, prev, curr, mid, match_edges=True, aligned=curr.get("_dialogue_pause"))
        if not quiet:
            continue
        left, right = quiet
        duration = (right-left)/MS
        if not 550 <= duration <= 1400:
            continue
        kind, center = beat
        pulse = radio_cadence.pulse_at(base[:, 0], left, right, prev, curr)
        local = (pulse[0]-190)*.8 if pulse else 0
        target = max(before.get("pause_ms", 0), round(center+local+.10*(duration-850)))
        trim = min(440*MS, right-left-target*MS)
        if trim < 75*MS:
            continue
        # Inspect the entire splice including the crossfade. Quiet_at also
        # requires sound on both sides and rejects discontinuous silence.
        a = (left+right-trim)//2
        cut = base[a-6*MS:a+trim+6*MS]
        if np.max(abs(cut)) > .003 or np.max(np.mean(cut**2, axis=0)) > 10**(-63/10):
            continue
        overlaps = [g for g in gaps if g.left < right and left < g.right]
        if overlaps:
            old = overlaps[0]
            if (len(overlaps) != 1 or old.line != curr["line"] or old.rhythm or old.trim <= 0
                    or old.response not in ("reply", "answer", "certain", "follow_up")):
                continue
            gaps.remove(old)
        gaps.append(Gap(curr["line"], "emotion_"+kind, left, right, trim, bool(pulse)))


def _partner_rests(base, rows, lines, script, gaps):
    """Adjust a real, shared silence. Never compress speech to hit a target."""
    # A very short clause can defeat the clause splitter. Independently
    # check the entire take against voiced duration before trusting any seam.
    groups = {r["group"] for r in rows if r.get("partner_reply") and r["boundary"] == "tahmini"
              and not r.get("_dialogue_pause")}
    blocked = {r["group"] for r in rows if r.get("_word_frames") or r.get("reply_alignment") == "uncertain"}
    candidates = [r for r in rows if r["group"] in groups and r["group"] not in blocked]
    windows = radio_joint.measure(candidates, lines, base[:, 0]) if candidates else {}
    for i, curr in enumerate(rows):
        note = curr.get("partner_reply")
        if not note or not i:
            continue
        prev = rows[i-1]
        mid = (prev["end_frame"]+curr["start_frame"])//2
        a, b = windows.get(prev["line"]), windows.get(curr["line"])
        verified = (a and b and prev["group"] == curr["group"] and a["end_frame"] <= mid <= b["start_frame"])
        quiet = shared_quiet(base, prev, curr, mid, match_edges=True,
                             aligned=curr.get("_dialogue_pause") or verified)
        if not quiet:
            continue
        left, right = quiet
        duration = (right-left)/MS
        if (not 125 <= duration <= 1250 or min(mid-left, right-mid) < 35*MS
                or any(g.left < right and g.right > left for g in gaps)):
            continue
        pulse = radio_cadence.pulse_at(base[:, 0], left, right, prev, curr)
        actor = (script.get("cast") or {}).get(lines[i].get("speaker")) or {}
        pace = (actor.get("speech") or {}).get("pace")
        target = radio_reaction.ADAPTIVE[note["kind"]].gap_ms
        target += {"atik": -20, "ölçülü": 25}.get(pace, 0)
        if pulse:
            target += round(.45*(pulse[0]-200))
        # Keep part of the actors' own rhythm and any longer scripted rest.
        target = max(lines[i-1].get("pause_ms", 0), 155, round(.83*target + .17*duration))
        note["gap_ms"] = round(duration)
        if verified:
            note["alignment"] = "speech"
        trim = max(-115*MS, min(340*MS, right-left-target*MS))
        if abs(trim) < 60*MS or (trim < 0 and radio_reply_mix._early_rest(
                base[curr["start_frame"]:curr["end_frame"]])):
            continue
        # Crossfade only low room noise. Adding time requires actual silence.
        center = (right+left)//2
        half = trim//2+6*MS if trim > 0 else 30*MS
        if verified and not a["end_frame"] <= center-half < center+half <= b["start_frame"]:
            continue
        cut = base[center-half:center+half]
        if trim < 0:
            if np.max(abs(cut)) >= .0001:
                continue
        elif np.max(abs(cut)) > .003 or np.max(np.mean(cut**2, axis=0)) > 10**(-63/10):
            continue
        gaps.append(Gap(curr["line"], "partner", left, right, trim, bool(pulse)))


def _consider_answer(base, rows, lines, gaps):
    """Allow a beat inside shared takes only. Separate takes have their own spacing."""
    for i in range(1, len(rows)):
        prev, row = rows[i-1:i+1]
        before, answer = lines[i-1:i+1]
        pause_ms = before.get("pause_ms")
        if (prev["group"] != row["group"] or not before["text"].rstrip().endswith("?")
                or len(answer["text"].split()) < 5
                or len(before["text"].split()) < 4 or (pause_ms is not None and not 210 <= pause_ms <= 330)
                or row.get("quick_entry") or row.get("response") or row.get("handoff")
                or prev["scene"] != row["scene"] or prev["name"] == row["name"]
                or prev["end_frame"] > row["start_frame"] or any(
                    r["mode"] != "scene" or r.get("_overlap") or r.get("impulse")
                    or r.get("boundary") not in ("tek","ayrı") or r.get("reaction")
                    or r.get("during","none") != "none" for r in (prev,row))
                or prev.get("after","none") != "none" or row.get("before","none") != "none"
                or answer.get("emotion") in ("urgency","anger","fear") or answer.get("entrance")
                or any(g.line == row["line"] for g in gaps)):
            continue
        mid = (prev["end_frame"]+row["start_frame"])//2
        pause = shared_quiet(base, prev, row, mid, match_edges=True)
        if not pause:
            continue
        a, b = pause
        if not 95*MS <= b-a < 330*MS or any(g.left < b and g.right > a for g in gaps):
            continue
        target = (390+min(100, 5*len(answer["text"].split())))*MS
        gaps.append(Gap(row["line"], "considered_answer", a, b, -min(180*MS, target-(b-a)), True))


def arrange(base, rows, lines, meta, *, script=None, contact_gaps=()):
    active = (script or {}).get("turn_style") == radio_exchange.STYLE
    rethink = active and script.get("rethink_style") in radio_rethink.STYLES
    if rethink:
        radio_rethink.mark(script, rows, lines)
    if active:
        radio_hurt.mark(script, rows, lines)
        radio_face.mark_gaze(script, rows, lines)
        radio_preparation.mark(script, rows, lines)
        radio_sentence.mark(script, rows, lines)
        radio_rejoin.mark(script, rows, lines)
    radio_breath_plan.mark(script or {}, rows, lines)
    gaps = identify(rows, lines, base[:, 0], script=script)
    if active and script.get("hidden_doubt_style") == radio_perception.DOUBT_STYLE:
        _doubt_pauses(base, rows, lines, gaps)
    if active and script.get("attunement_style") == radio_attunement.DYNAMIC:
        _partner_rests(base, rows, lines, script, gaps)
    if active and (script.get("completion_style") in radio_completion.STYLES
                   or script.get("resume_style") == radio_rejoin.RESUME_STYLE
                   or script.get("spontaneous_style") == radio_interplay.SPONTANEOUS_STYLE
                   or script.get("smile_exchange_style") == radio_smile.EXCHANGE_STYLE):
        _timed_replies(base, rows, lines, script, gaps)
        for row in rows:
            if row.get("resumption"):
                row["_keep_air"] = True
    if active and script.get("conversation_style") == radio_interplay.CONVERSATION_STYLE:
        for i, row in enumerate(rows[1:], 1):
            kind = "stop" if row.get("entrance") == "stop" else row.get("response")
            if kind not in ("stop", "weigh", "hesitate"):
                continue
            prev = rows[i-1]
            boundary = (prev["end_frame"]+row["start_frame"])//2
            quiet = quiet_at(base[:, 0], prev["start_frame"], row["end_frame"], boundary)
            edit = radio_pause.turn(base, prev, row, lines[i-1], lines[i], kind, quiet)
            if edit:
                left, right, trim = edit
                if all(right <= g.left or left >= g.right for g in gaps):
                    gaps.append(Gap(row["line"], kind, left, right, trim, True))
    for row, line in zip(rows, lines, strict=True):
        span = radio_impulse.clause_break(row, line)
        if not span:
            continue
        # Tempo comes from the space between two thoughts, never faster
        # playback. Neither channel may contain an intake of breath.
        left, right = span
        if (345*MS <= right-left <= 620*MS and np.max(abs(base[left:right])) < .0001
                and np.max(abs(base[max(row["start_frame"], left-160*MS):left, 0])) > .01
                and np.max(abs(base[right:min(row["end_frame"], right+160*MS), 0])) > .01
                and all(right <= g.left or left >= g.right for g in gaps)):
            trim = min(105*MS, right-left-270*MS)
            gaps.append(Gap(row["line"], "anger_tempo", left, right, trim))
    for n, kind, left, right, extra in radio_entry.plan(rows, lines, base[:, 0]):
        if all(right <= g.left or left >= g.right for g in gaps):
            gaps.append(Gap(n, kind, left, right, -extra))
    if rethink:
        tighten = script.get("unsaid_style") == radio_perception.UNSAID_STYLE
        for n, left, right, extra in radio_pause.reconsider(rows, lines, base, gaps, tighten=tighten):
            gaps.append(Gap(n, "self_edit", left, right, -extra))
    for n, kind, left, right, extra in radio_pause.planned(rows, lines, base[:, 0], corrections=active,
                                                         repetitions_only=rethink):
        if all(right <= g.left or left >= g.right for g in gaps):
            gaps.append(Gap(n, kind, left, right, -extra))
    for n, left, right, extra in radio_startle.plan(rows, lines, base, gaps):
        gaps.append(Gap(n, "sound_pause", left, right, -extra))
    for n, left, right, extra in radio_pause.hesitations(rows, lines, base, gaps):
        gaps.append(Gap(n, "hidden_pause", left, right, -extra))
    if (script or {}).get("listening_style") in radio_listener.STYLES:
        radio_reply_mix.rests(script, rows, lines, base, gaps, quiet_at, Gap)
    if active and script.get("return_style") == radio_rejoin.STYLE:
        _rejoin(base, rows, lines, script, gaps)
    if active and script.get("pace_style") == radio_pacing.STYLE:
        _pace_exchange(base, rows, lines, script, gaps)
    if active and script.get("dialogue_timing_style") == radio_rethink.TIMING_STYLE:
        _emotional_pauses(base, rows, lines, gaps)
    for line, left, right, extra in radio_endings.spacing(base, rows, lines, gaps, quiet_at, script=script):
        gaps.append(Gap(line, "word_space", left, right, -extra))
    if active and script.get("sentence_style") == radio_sentence.STYLE:
        for line, left, right, trim in radio_sentence.rests(rows, lines, base, gaps):
            gaps.append(Gap(line, "phrase_rest", left, right, trim))
    if (script or {}).get("breath_style") in radio_breath_plan.STYLES:
        natural = script["breath_style"] == radio_breath_plan.DYNAMIC
        for line, left, right, extra in radio_breath_plan.plan(rows, lines, base, gaps, natural=natural):
            gaps.append(Gap(line, "breath_space", left, right, -extra))
    if active:
        _consider_answer(base, rows, lines, gaps)
    if (script or {}).get("settle_style") == radio_reassure.SETTLE_STYLE:
        for line, left, right, extra in radio_reassure.rests(script, rows, lines, base, gaps, _timed_handoff):
            gaps.append(Gap(line, "after_support", left, right, -extra))
    # A breath or the end of a word on the other channel is also a veto.
    def safe_other_channel(g):
        if g.response == "dialogue_insert":
            return np.max(abs(base[g.left:g.right, 1]), initial=0.) < .0001
        if g.response in ("sound_pause", "hidden_pause", "stop", "weigh", "hesitate", "breath_space", "considered_answer"):
            return True  # These planners already check both channels.
        row = rows[g.line-1]
        if (not g.measured and not active and not row.get("impulse") and not row.get("address")
                and not row.get("insight") and not row.get("subtext") and not row.get("perception")
                and not row.get("scene_tone") and not row.get("physical_beat")
                and (row.get("acting") or {}).get("source") != "exchange"):
            return True
        samples = base[g.left:g.right, 1]
        if g.response == "after_apology":
            return np.max(abs(samples)) < .0001
        # Gaps between independent recordings need not span whole analysis frames.
        if len(samples) % (5*MS):
            return np.max(abs(samples)) < .0001
        frames = samples.reshape(-1, 5*MS)
        return np.max(abs(frames)) < .006 and np.max(np.mean(frames**2, axis=1)) < 10**(-55/10)

    gaps = [g for g in gaps if safe_other_channel(g)]
    for extra in contact_gaps:
        if (extra.response == "contact_pause" and -185*MS <= extra.trim < 0
                and 0 <= extra.left < extra.right <= len(base)
                and np.max(abs(base[extra.left:extra.right])) < .006
                and all(extra.right <= g.left or extra.left >= g.right for g in gaps)):
            gaps.append(extra)
    radio_silent.protect(script, rows, lines, base, gaps)
    gaps.sort(key=lambda g: g.left)
    if not gaps:
        radio_startle.place(rows, lambda frame: frame)
        return base, meta, []
    starts = [g.left for g in gaps]
    sums = [0]
    for g in gaps:
        sums.append(sums[-1]+g.trim)

    def remap(frame):
        i = bisect_right(starts, frame)
        if i and frame < gaps[i-1].right:
            g = gaps[i-1]
            return frame-sums[i-1]-round((frame-g.left)*g.trim/(g.right-g.left))
        return frame-sums[i]

    for row in rows:
        if window := row.get("_admission_window"):
            row["_admission_window"] = tuple(remap(frame) for frame in window)
        if row.get("_word_frames"):
            origin = row["start_frame"]
            row["_word_frames"] = [[remap(origin+start)-remap(origin), remap(origin+end)-remap(origin)]
                                   for start,end in row["_word_frames"]]
        for edge in ("start", "end"):
            key = edge+"_frame"
            row["base_"+key] = row[key]
            row[key] = remap(row[key])
            row[edge+"_ms"] = round(row[key]/MS)
    for g in gaps:
        row = rows[g.line-1]
        if g.response == "partner":
            row["partner_reply"].update(change_ms=round(-g.trim/MS), gap_ms=round((g.right-g.left-g.trim)/MS))
        if g.response == "phrase_rest":
            row["sentence_rhythm"]["change_ms"] = round(-g.trim/MS)
        if row.get("address") and g.response in ("reply", "answer", "certain", "follow_up"):
            row["address"]["gap_change_ms"] = round(-g.trim/MS)
        if g.measured:
            rows[g.line-1]["_cadence"] = g.response
        if g.response == "word_space":
            row["reply_space_ms"] = round(-g.trim/MS)
        if g.response.startswith("emotion_"):
            row["emotional_pause"] = dict(kind=g.response, recorded_ms=round((g.right-g.left)/MS),
                                          duration_ms=round((g.right-g.left-g.trim)/MS))
        if g.response == "breath_space":
            row["breath_space"] = {
                "added_ms": round(-g.trim/MS), "start_ms": round((remap(g.left)-row["start_frame"])/MS),
                "duration_ms": round((g.right-g.left-g.trim)/MS),
            }
        if g.response == "settle":
            rows[g.line-1]["acting"]["pause_added_ms"] = round(-g.trim/MS)
        if g.response == "anger_tempo":
            rows[g.line-1]["clause_change_ms"] = round(-g.trim/MS)
        if g.response == "hidden_pause":
            row["hesitation"] = {
                "after_word": row["hesitation_after"], "added_ms": round(-g.trim/MS),
                "start_ms": round((remap(g.left)-row["start_frame"])/MS),
                "duration_ms": round((g.right-g.left-g.trim)/MS),
            }
        if g.response in PLAYS and g.response != "hesitate":
            rows[g.line-1]["_reply_window"] = (remap(g.left), remap(g.right))
            if rows[g.line-1].get("impulse"):
                rows[g.line-1]["reply_change_ms"] = round(-g.trim/MS)
        if g.response in radio_pause.TARGET:
            row = rows[g.line-1]
            row["rest"] = dict(kind=g.response, start_ms=round((remap(g.left)-row["start_frame"])/MS),
                               duration_ms=round((g.right-g.left-g.trim)/MS))
    radio_startle.place(rows, remap)
    takes = [dict(t, start=remap(t["start"]), end=remap(t["end"])) for t in meta["takes"]]
    return shorten(base, gaps), dict(meta, takes=takes), gaps


def interruptions(rows, offset):
    """Record actual overlap only. A short silence stays a reply, not a cut."""
    for left, right in zip(rows, rows[1:]):
        if (left["scene"] != right["scene"] or left["mode"] != "scene" or right["mode"] != "scene"
                or left["name"] == right["name"]):
            continue
        start = right["start_ms"]
        end = min(left["end_ms"], right["end_ms"])
        if end > start:
            event = dict(line=right["line"], when="interruption", overlap_ms=end-start,
                         start_ms=start+offset, end_ms=end+offset)
            entry = right.get("quick_entry") or {}
            if "take_overlap_ms" in entry:
                event["word_overlap_ms"] = entry["word_overlap_ms"]
            yield event


def events(gaps, offset):
    shift = 0
    for g in gaps:
        change = {"added_ms": round(-g.trim/MS)} if g.trim < 0 else {"removed_ms": round(g.trim/MS)}
        if g.measured:
            change["cadence"] = True
        if g.rhythm:
            change["character_rhythm"] = g.rhythm
        dramatic = g.response in radio_pause.TARGET or g.response == "pace_grave_admission"
        when = "dramatic_pause" if dramatic else ("bridge" if g.trim < 0 else "reply")
        if g.response in ("anger_tempo", "hidden_pause", "hesitate", "breath_space", "self_edit", "phrase_rest", "contact_pause"):
            when = "clause_gap"
        yield dict(line=g.line, when=when, response=g.response,
                   base_start_ms=round(g.left/MS), base_end_ms=round(g.right/MS),
                   start_ms=offset+round((g.left-shift)/MS),
                   end_ms=offset+round((g.right-shift-g.trim)/MS),
                   **change)
        shift += g.trim
