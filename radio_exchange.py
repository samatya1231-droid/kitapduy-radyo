"""Direct the same exchange in the recording booth and on the studio timeline."""
import re

import radio_completion
import radio_dialogue as dialogue
import radio_disclosure
import radio_emotion
import radio_interplay
import radio_preparation
import radio_rejoin
import radio_rethink
import radio_turns
from radio_profiles import PERCEPTION_STYLE
from radio_reaction import EXCHANGE_STYLE, NO_DOUBT, PLAYS, SHORT_REPLIES, plain, play

STYLE = EXCHANGE_STYLE
HEARD_DENIAL = "heard_denial"

_LISTEN = re.compile(r"^(?:hi hi|hihim|hmm|anliyorum|devam et|devam edin|dinliyorum|sonra|ya sonra)$")
_FLOOR = re.compile(r"\b(?:sozu (?:ona |geri )?birak|dinledigini (?:belli et|goster)|kisa onay ver)\b")
_WAIT = re.compile(r"\b(?:acele etme|araya girme|sozunu kesme|bitirince|bekle|bekledikten sonra|"
                   r"duraksayip bekle|izin ver|nefes al|es ver|es birak|sozunu (?:kesmeden|bitirmesini))\b")
_FAST = re.compile(r"\b(?:dusunmeden|beklemeden)\b")
_HESITATE = re.compile(r"\b(?:tereddut\w*|kararsiz\w*|duraksay\w*|cekine\w*|sozu ara|"
                       r"kelime\w* ara|sozcug\w* ara|cevabi tart)\b")
_BREAK = re.compile(r"(?:…+|\.{3,}|[—–])")


def correction(text, *, repetitions_only=False):
    """A change of mind inside a sentence. Never add an interjection or guess new words."""
    parts = _BREAK.split(text)
    if len(parts) != 2:
        return None
    left, right = map(plain, parts)
    if not left or not right:
        return None
    if ((not repetitions_only and re.match(r"(?:hayir|yok yok|daha dogrusu|demek istedigim|yani|pardon)\b", right))
            or (left in ("ben", "biz", "bunu", "o", "sey", "ama") and right.startswith(left+" "))):
        return left, right
    return None


def reaction(script, before, line, heard, beat):
    """A question about a newly admitted fact need not be a routine challenge."""
    intent = play(before, line, heard, beat)
    if intent in ("shock", "absorb", "check") and radio_disclosure.reception(script, line, beat):
        return None
    if intent == "check" and not beat and radio_disclosure.reading(script, line) == "admission":
        return None
    return intent


def entry_cue(line, cue):
    """Waiting for an answer after asking is not a pause before the question."""
    if (line.get("perception") or {}).get("kind") == HEARD_DENIAL:
        return re.sub(r"\b(?:cevabi|cevabini|yaniti|yanitini) bekle$", "", cue).strip()
    return cue


def score(lines, beats, script, rows=None, *, space=None):
    # The actor's permanent "keskin" or "tereddütlü" tone is not a timing command.
    local = [dict(t, direction=radio_emotion._parts(t, script)[1]) for t in lines]
    replies = dialogue.plan(local, beats, rows)
    entries = [None]*len(lines)
    hold = [False]*len(lines)
    last_cut = -5
    rethink = script.get("rethink_style") in radio_rethink.STYLES

    def active(i):
        a, b = local[i-1:i+1]
        if not dialogue._pair(a, b) or any(t.get("action_frame") == "reported" for t in (a, b)):
            return False
        if rows is None:
            return True
        x, y = rows[i-1:i+1]
        return (x["scene"] == y["scene"] and x["name"] != y["name"] and x["mode"] == y["mode"] == "scene"
                and not radio_turns.protected(x, y)
                and not any(t.get("action_frame") == "reported" for t in (x, y)))

    for i in range(1, len(local)):
        a, b = local[i-1:i+1]
        cue = entry_cue(b, plain(b["direction"]))
        if rows is not None and rows[i]["scene"] != rows[i-1]["scene"]:
            last_cut = i-5
        if not active(i):
            replies[i] = None
            continue
        if radio_preparation.choice(script, a, b, beats[i] if beats else None, timing=True):
            replies[i], hold[i] = None, True
            continue
        fast = _FAST.search(cue) or NO_DOUBT.search(cue)
        conversation = script.get("conversation_style") == radio_interplay.CONVERSATION_STYLE
        if conversation and radio_interplay.let_finish(cue):
            timing = radio_interplay.immediate_cue(script, a, cue)
            if timing != cue:
                cue = timing
                b = local[i] = dict(b, direction=cue)
        if (_WAIT.search(cue) or (not fast and dialogue.waiting(cue))
                or (conversation and radio_interplay.let_finish(cue))):
            replies[i], hold[i] = None, True
            continue
        if fast:
            cue = NO_DOUBT.sub("hemen", _FAST.sub("hemen", cue))
            b = local[i] = dict(b, direction=cue)
        entry = radio_interplay.cut_choice(a, b, cue) if conversation else dialogue.entry(a, b)
        if entry == "echo" and radio_disclosure.reception(script, b, beats[i]):
            entry = None
        if entry == "press" and ((b.get("perception") and script.get("perception_style") == PERCEPTION_STYLE)
                                 or radio_disclosure.reading(script, b)):
            # A short question can be tentative. Keep the writer's original pause for the studio.
            entry = None
        if (replies[i] and replies[i].kind in ("probe", "pivot", "rally")
                and radio_disclosure.reading(script, b) and not beats[i]):
            replies[i] = None
        intent = reaction(script, a, b, beats[i-1], beats[i])
        broken = dialogue._ends(a, "—", "–", "…", "...")
        # A supplied ending and a hostile interruption sound very different.
        if (broken and not radio_turns.CUT.search(cue)
                and (radio_completion.DIRECTED.search(cue) or b["text"].lstrip().startswith(("…", "...")))):
            replies[i] = dialogue.Reply("finish", i-1)
        elif entry == "cut_in":
            if i-last_cut < 5:
                entry = "pickup"
            else:
                last_cut = i
            entries[i], replies[i] = entry, None
        elif entry in ("pickup", "echo") or intent in ("absorb", "admit", "steady", "offer", "shock"):
            entries[i] = entry
            replies[i] = None
        elif (i+1 < len(local) and active(i+1) and a["speaker"] == local[i+1]["speaker"]
              and a.get("character") == local[i+1].get("character") and "?" not in a["text"]
              and not dialogue._ends(a, "—", "–") and b["pause_ms"] >= 0 and a["pause_ms"] >= 0
              and _LISTEN.fullmatch(plain(b["text"])) and (broken or _FLOOR.search(cue))
              and not radio_turns.CUT.search(plain(local[i+1]["direction"]))):
            replies[i] = dialogue.Reply("listen", i-1)
        elif (not fast and correction(b["text"], repetitions_only=rethink) and b.get("emotion") != "neutral"
              and not radio_turns.CUT.search(cue)):
            replies[i] = dialogue.Reply("repair", i-1)
        elif (replies[i-1] and replies[i-1].kind == "listen"
              and not intent and not _HESITATE.search(cue)):
            replies[i] = dialogue.Reply("keep_floor", i-2)
        elif (not fast and not intent and _HESITATE.search(cue) and b.get("emotion") != "neutral"):
            replies[i] = dialogue.Reply("search", i-1)
        elif not replies[i]:
            entries[i] = entry
    if script.get("interplay_style") == radio_interplay.STYLE:
        radio_interplay.plan(local, script, entries, replies, hold, rows, space, beats)
    radio_completion.plan(script, local, replies, entries, hold, rows, space, beats=beats)
    radio_interplay.mark_entries(local, script, entries, hold, rows, space)
    if script.get("resume_style") == radio_rejoin.RESUME_STYLE:
        for i, reply in enumerate(replies):
            if reply and reply.kind == "resume" and (i < 2 or entries[i-1] != "cut_in" or hold[i-1]
                                                     or radio_rejoin.abandoned(local[i])):
                # The interruption can be vetoed later by the room, listener or cut budget.
                replies[i] = None
    return local, replies, entries, hold


def direct(lines, source, beats, script, *, space=None):
    local, replies, entries, hold = score(source, beats, script, space=space)
    out = radio_turns.prepare(lines, source, choices=entries)
    for i in range(1, len(out)):
        if "_entry_window_ms" in local[i]:
            out[i]["_entry_window_ms"] = local[i]["_entry_window_ms"]
        if hold[i]:
            out[i]["_wait"] = True
        elif replies[i]:
            kind = replies[i].kind
            out[i]["_response"] = kind
            if kind == "finish" and local[i].get("_completion"):
                tone = local[i]["_completion"]
                out[i-1]["_offer_sentence"] = out[i]["_finish_sentence"] = tone
                actor = (script.get("cast") or {}).get(local[i]["speaker"])
                out[i-1]["pause_ms"] = radio_completion.target(tone, actor, None)
            elif kind in SHORT_REPLIES:
                out[i-1]["pause_ms"] = min(out[i-1]["pause_ms"], PLAYS[kind].wait_ms)
        elif entries[i] == "cut_in":
            out[i-1]["_interrupted"] = True
            out[i]["_protect_edge"] = True
            if local[i].get("_takeover") and out[i].get("_handoff") == "cut_in":
                out[i]["_takeover"] = True
        if local[i].get("_entrance"):
            out[i]["_entrance"] = local[i]["_entrance"]
            if local[i]["_entrance"] in radio_interplay.QUICK_MS:
                # Don't split a joint take or shorten the written pause on
                # speculation. Only the mixer can verify the recorded edges.
                out[i-1]["pause_ms"] = source[i-1]["pause_ms"]
                out[i-1]["_yield_floor"] = True
                if (script.get("floor_style") == radio_interplay.FLOOR_STYLE
                        and local[i]["_entrance"] in radio_interplay.RELEASE):
                    out[i-1]["_release_cue"] = radio_interplay.RELEASE[local[i]["_entrance"]]
                if script.get("anticipation_style") == radio_interplay.ANTICIPATION_STYLE:
                    # Keep the full ending in separate takes. In a shared
                    # take the stereo editor alone owns this boundary.
                    out[i]["_anticipation"] = True
                    out[i-1]["pause_ms"] = max(100, source[i-1]["pause_ms"])
                elif local[i].get("_quick_edge"):
                    out[i]["_quick_edge"] = True
        if local[i]["direction"] != source[i].get("direction"):
            out[i]["_local_cue"] = local[i]["direction"]
    return out


def timing(script, line, kind, target):
    """A small preference for the actor's own pace. Never hasten a revelation or a cut."""
    if kind not in ("listen", "keep_floor", "finish", "repair", "answer", "reply", "search", "decide", "certain"):
        return target
    actor = (script.get("cast") or {}).get(line.get("speaker")) or {}
    pace = (actor.get("speech") or {}).get("pace")
    return target + {"atik": -25, "ölçülü": 35}.get(pace, 0)
