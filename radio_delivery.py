"""One delivery per actor. Keep local acting and diction cues in complete clauses."""

import re
import radio_reaction

from pilot_gemini import NARRATOR_DELIVERY, extract_local_direction
import radio_address
import radio_affection
import radio_articulation
import radio_attunement
import radio_breath_plan
import radio_completion
import radio_distance
import radio_soundscape
import radio_startle
import radio_reassure
import radio_contact_reply
import radio_emotion
import radio_habits
import radio_hurt
import radio_genre
import radio_impulse
import radio_influence
import radio_outburst
import radio_listener
import radio_line_arc
import radio_face
import radio_sentence
import radio_scene_flow
import radio_smile
import radio_smalltalk
import radio_preparation
import radio_rethink
import radio_rejoin
import radio_pacing
import radio_disclosure
import radio_confessor
import radio_interplay
import radio_knowledge
import radio_perception
import radio_privacy
import radio_physical
import radio_phrasing
import radio_subtext
from radio_reaction import EXCHANGE_STYLE, PLAYS, RESPONSES, SHORT_REPLIES, classify, plain
from radio_turns import GAPS, NOTES, protected

LEGACY_STYLE = "actor-v1"
STYLE = "actor-v2"
IDENTITY_STYLE = "emotion-voice-v1"
_VOICE = "Ses rengini koru. Yaşın ve aksanın aynı kalsın."
# Fit in the space already reserved for _VOICE. Keep the actor card, diction,
# and the actual acting instruction, even on the longest two-person turns.
_INFLECTION = {
    "fear": "Tınıyı koru. Korkuyu nefeste duyur.",
    "anger": "Tınıyı koru. Öfkeyi vurguyla ver.",
    "surprise": "Tınıyı koru. Şaşkınlığı ilk vurguda ver.",
    "hidden": "Tınıyı koru. Tereddüdü ritimde hissettir.",
    "probe": "Tınıyı koru. Sorunun sonunu aceleye getirme.",
    "recovery": "Tınıyı koru. Olağan ritmine yavaşça dön.",
}


def _direction(parts, voice):
    """Keep the full age and accent reminder whenever the acting cue fits."""
    text = " ".join(parts)
    if voice != _VOICE:
        full = text.replace(voice, _VOICE + " " + voice.removeprefix("Tınıyı koru. "), 1)
        if len(full) <= 250:
            return full
    return text


def voice_intent(original, beat):
    """Use performance metadata only. A character can talk *about* fear calmly."""
    beat = beat or {}
    if beat.get("lingering"):
        return "recovery"
    if original.get("undertone") == "fear":
        return "hidden"
    if (original.get("perception") or {}).get("kind") == "probe":
        return "probe"
    if original.get("sound_reply") or original.get("sound_beat"):
        # Keep the specific listen/startle direction selected for this actor.
        return "reaction"
    emotion = beat.get("emotion") or original.get("emotion")
    if beat.get("stage") == "release" and (
            emotion in _INFLECTION or beat.get("from_emotion") in _INFLECTION):
        return "recovery"
    if emotion in ("fear", "anger", "surprise"):
        return "hidden" if beat.get("stage") == "held" else emotion


_QUIET = re.compile(r"\b(?:fisild\w*|fisilti\w*|sesini (?:kis|alcalt)\w*|alcak ses\w*|"
                    r"sir (?:ver|paylas)\w*|kulagina|nefesli ses)\b")
_DISGUISE = re.compile(r"\b(?:kiliginda|taklit et|sesini degistir|sesini gizle|yasli (?:adam|kitapci)\w*)\b")
_CHANGE = re.compile(r"\b(?:haykir\w*|bagirarak|ciglik\w*|hickir\w*|aglayarak|soluklan\w*)\b")


def disguised(direction):
    cue = plain(direction)
    return bool(_DISGUISE.search(cue) or re.search(
        r"\b(?:kiligin[ad]\w*|ihtiyarin ses\w*|yasli (?:catalli )?ses\w*|"
        r"sesini (?:taklit|sakla)\w*|baska (?:bir )?sesle)\b", cue))


def intentional(direction, *, include_disguise=True):
    cue = plain(direction)
    return bool(_QUIET.search(cue) or _CHANGE.search(cue) or (include_disguise and _DISGUISE.search(cue)))


def clauses(direction):
    return [part.strip().rstrip(".") + "." if not part.endswith(("!", "?")) else part
            for part in re.split(r"(?<=[.!?])\s+", direction.strip()) if part.strip()]


def _identity(direction, narration):
    for part in clauses(direction):
        cue = plain(part)
        if narration and _QUIET.search(cue):
            continue
        # A temporary concealment instruction can otherwise follow the actor for a whole book.
        if radio_emotion.MASK.search(cue) and radio_emotion._hint(cue):
            continue
        yield part


def _actor_card(original, script, narration):
    slot = original["speaker"]
    actor = dict((script.get("cast") or {}).get(slot) or {})
    delivery = (script.get("performance") or {}).get(original.get("character")) or actor.get("delivery")
    delivery = delivery or (NARRATOR_DELIVERY if slot == "N" else "")
    local = original["direction"]
    if delivery and local.startswith(delivery.strip().rstrip(".") + ". "):
        local = extract_local_direction(local, dict(actor, delivery=delivery))
    base = list(_identity(delivery, narration))
    persona = list(_identity(actor.get("vocal_persona") or "", narration))
    if persona and len(" ".join(base+persona)) <= 98:
        base += persona
    local = [p for p in clauses(local) if not narration or not _QUIET.search(plain(p))]
    if script.get("smalltalk_style") == radio_smalltalk.STYLE:
        local = [p for p in local if plain(p) not in radio_smalltalk.NOTES]
    return actor, base, local


def _diction(base, line, script):
    if script.get("diction_style") == "tr-v1" and any(
            "ş" in w and ("s" in w or "şt" in w) for w in line["text"].lower().split()):
        base.append("Ş sesini net söyle.")
    style = script.get("articulation_style")
    if style in (radio_articulation.LEGACY_STYLE, radio_articulation.STYLE):
        note = radio_articulation.cue(line["text"], style=style)
        if note and len(" ".join(base + [note])) <= 250:
            base.append(note)


def everyday(line, script, cue, *, serious, replace_local=False):
    """Replace a generic answer or repeated onset, keeping identity and every local cue."""
    actor, parts, local = _actor_card(line, script, False)
    if any(intentional(p) for p in local):
        return
    if serious:
        parts = radio_attunement.serious(parts)
    parts.append(_VOICE)
    _diction(parts, line, script)
    if not replace_local:
        parts += [p for p in local if p not in parts]
    pace = radio_habits.PACE.get(radio_habits.clean(actor.get("speech")).get("pace"))
    if pace and pace not in parts and len(" ".join(parts+[pace, cue])) <= 250:
        parts.append(pace)
    direction = " ".join(parts+[cue])
    if len(direction) <= 250:
        return direction


def resume_turns(script, scene, turns, members, *, joint):
    """Keep both ends of the same sentence in one performance whenever the model allows."""
    for i, kind in radio_rejoin.resumptions(script, scene, turns, members):
        group = turns[i-2:i+1]
        shared = kind == radio_rejoin.SHARED
        originals = scene["lines"][i-2:i+1]
        cues = radio_rejoin.shared_cues(originals) if shared else (
            "Son sözcüğü tam söyle. Cümleyi kapatmadan sözü ona bırak.",
            "Son heceyi yakala. İlk vurgudan sonra geri çekil, ona yer aç.",
            radio_rejoin.RESUMPTIONS[kind][1])
        directions = [everyday(t, script, cue, serious=False, replace_local=shared)
                      for t, cue in zip(originals, cues, strict=True)]
        if not all(directions):
            continue
        for turn, direction in zip(group, directions, strict=True):
            turn["direction"] = direction
        group[2]["_resumption"] = kind
        if shared:
            group[2].pop("_reply_shape", None)
            group[2]["_expressive"] = True
            continue
        group[2]["_response"] = "resume"
        if joint and len(" ".join(t["text"] for t in group)) <= 450:
            # A negative pause would force a second take. Keep the actor's last
            # syllable, even if a later capacity limit separates the recordings.
            group[0]["pause_ms"] = GAPS["cut_in"]
            group[1].pop("_entry_window_ms", None)
            group[1].pop("_takeover", None)


def stable(line, original, script, beat, previous=None, *, pair=False, heard=None, members=(), tone=None, space=None,
           recall=None, influence=None, pair_cue=None, reassurance=None, settling=None):
    """Use the same voice prefix even when a long intention crowds out optional cues."""
    slot = original["speaker"]
    mode = "narration" if slot == "N" else original.get("perspective", "scene")
    narration = mode == "narration"
    actor, base, local = _actor_card(original, script, narration)
    if script.get("effort_style") == radio_physical.EFFORT_STYLE and original.get("effort_repeat"):
        movement = script.get("movement_voice_style") == radio_physical.MOVEMENT_VOICE_STYLE
        postures = script.get("posture_style") == radio_physical.POSTURE_STYLE
        recovery = script.get("recovery_style") == radio_physical.RECOVERY_STYLE
        local = [p for p in local if not radio_physical.describes_effort(
            p, movement=movement, postures=postures, recovery=recovery)]
    # The writer tag only chooses a reading. Don't pass it on to the actor
    # if another direction wins, or if a saved take has no matching decision.
    rethink_local = " ".join(local)
    preparing = radio_preparation.choice(script, previous, original, beat)
    if (preparing and mode == "scene" and space not in ("telephone", "none")
            and not (recall or influence or pair_cue or (heard or {}).get("unresolved"))
            and not any(line.get(k) for k in ("_interrupted", "_handoff", "_response", "_entrance"))):
        direction = everyday(original, script, radio_preparation.CUES[preparing], serious=False)
        if direction:
            result = dict(line, direction=direction, _preparing=preparing, _expressive=True)
            result.pop("reply_preparation", None)
            return result
    if script.get("checked_anger_style") == radio_hurt.CHECK_STYLE:
        local = [p for p in local if plain(p) != radio_hurt.CHECK_NOTE]
    if script.get("confessor_style") == radio_confessor.STYLE:
        local = [p for p in local if plain(p) not in radio_confessor.NOTES]
    if (script.get("reception_style") == radio_disclosure.RECEPTION_STYLE and previous
            and plain(rethink_local) in radio_disclosure.NOTES):
        earlier = plain(radio_emotion._parts(previous, script)[1])
        if script.get("confessor_style") == radio_confessor.STYLE:
            earlier = radio_confessor.admission_note(earlier)
        # Writer hints must not leak into known facts or duplicate the selected acting cue.
        if radio_knowledge.grave_note(earlier):
            local = []
    if script.get("redirect_style") == radio_rethink.REDIRECT_STYLE:
        local = [p for p in local if plain(p) != plain(radio_rethink.REDIRECT_NOTE)]
    if script.get("farewell_style") == radio_rethink.FAREWELL_STYLE:
        local = [p for p in local if plain(p) != plain(radio_rethink.FAREWELL_NOTE)]
    if script.get("apology_style") == radio_rethink.APOLOGY_STYLE:
        local = [p for p in local if plain(p) not in (plain(radio_rethink.FAULT_NOTE),
                                                      plain(radio_rethink.APOLOGY_NOTE))]
    if script.get("apology_reply_style") == radio_rethink.REPLY_STYLE:
        local = [p for p in local if plain(p) != plain(radio_rethink.REPLY_NOTE)]
    if script.get("reunion_style") == radio_affection.REUNION_STYLE:
        local = [p for p in local if plain(p) not in (plain(radio_affection.RECOGNITION_NOTE),
                                                      plain(radio_affection.GRIEVANCE_NOTE))]
    body = radio_physical.reading(original, script)
    effort = (body and script.get("effort_style") == radio_physical.EFFORT_STYLE
              and radio_physical.effort_reading(original["physical_beat"]))
    if effort and (line.get("_interrupted") or line.get("_handoff") == "cut_in"
                   or any(intentional(p) or disguised(p) for p in local)):
        body = effort = None
    if effort and original["physical_beat"]["kind"] == "rising_angry":
        base = radio_attunement.serious(base)
    voice = _VOICE
    if script.get("identity_style") == IDENTITY_STYLE:
        intent = voice_intent(original, beat)
        if intent:
            line = dict(line, _expressive=True)
            # Keep identity protection, but do not reassert full anger or fear
            # when the actor is already easing out of that feeling.
            if (mode == "scene" and not body and not original.get("projection")
                    and not (script.get("mask_style") == radio_subtext.MASK_STYLE
                             and original.get("undertone") and original["undertone"] != "fear")
                    and not (intent in ("anger", "fear") and (beat or {}).get("scene_feeling"))
                    and not line.get("_wait") and not line.get("_interrupted")
                    and line.get("_handoff") not in ("pickup", "cut_in")
                    and original.get("action_frame") != "reported" and original.get("space") != "telephone"
                    and not any(intentional(p) for p in local)):
                voice = _INFLECTION.get(intent, voice)
    if body:
        # An unusually breathy or tremulous line must never train the series voice.
        line = dict(line, _expressive=True)
    # Reserve space before optional instructions, including a generic
    # response such as "rahatla" that could contradict unresolved tension.
    carry = (mode == "scene" and script.get("emotion_style") == radio_emotion.STYLE
             and beat and (beat.get("source") in ("comfort", "warning", "previous_scene")
                           or beat.get("scene_feeling")
                           or beat.get("unresolved") or beat.get("emotional_memory") or beat.get("stage") == "release")
             and not line.get("_interrupted") and not any(intentional(p) for p in local))
    impulse = None
    style = script.get("impulse_style")
    if (style in (radio_impulse.LEGACY_STYLE, radio_impulse.STYLE) and mode == "scene"
            and not line.get("_wait") and not line.get("_interrupted")
            and not any(intentional(p) for p in local)):
        impulse = radio_impulse.choose(previous, original, beat, script, pair=pair,
                                       heard=heard if style == radio_impulse.STYLE else None,
                                       response=line.get("_response"), entry=line.get("_handoff"))
    modern_address = script.get("address_style") == radio_address.STYLE
    address = None
    insight = None
    undertone = None
    if (not impulse and mode == "scene" and not line.get("_wait") and not line.get("_interrupted")
            and not any(intentional(p) for p in local)):
        undertone = radio_subtext.reading(original, script, beat, response=line.get("_response"),
                                          entry=line.get("_handoff"))
        if not undertone and previous and not intentional(previous.get("direction", "")):
            undertone = radio_perception.reading(original, script)
    if (not undertone and not impulse and not line.get("_wait") and not line.get("_interrupted")
            and not line.get("_response") and not line.get("_handoff")
            and not any(intentional(p) for p in local)
            and not (previous and intentional(previous.get("direction", "")))):
        insight = radio_knowledge.reading(original, script, beat)
        if not insight and modern_address and previous:
            address = radio_address.choose(previous, original, beat, script, members, heard=heard)
    listening = radio_listener.reading(script, original)
    attuned = None
    responsive = script.get("attunement_style") in (radio_attunement.STYLE, radio_attunement.DYNAMIC) and mode == "scene"
    if (responsive and not (body or beat or insight or undertone or line.get("_response"))
            and impulse in (None, "soothe") and listening in (None, "support", "reassure")
            and previous and not intentional(previous.get("direction", ""))
            and not any(intentional(p) for p in local)):
        attuned = radio_attunement.choose(script, previous, original, line, heard, " ".join(local),
                                           members, address, space=space)
    if (attuned and attuned != "share") or (responsive and radio_attunement.drops_humor(" ".join(local))):
        base = radio_attunement.serious(base)
    optional_local = None
    if narration:
        base.append("Tınıyı koru, dinleyiciye dolgun, normal konuşma gücünde anlat.")
    elif mode == "inner":
        base.append("Ses rengini koru. Kendi kendine düşün.")
    else:
        if (not body and not carry and not impulse and not insight and not undertone
                and (beat or {}).get("source") != "exchange"
                and local and len(" ".join(base+local[:1])) <= 154):
            optional_local = len(base)
            base.append(local[0])
        base.append(voice)
    voice_end = len(base)
    _diction(base, line, script)
    supportive = (reassurance and not carry and (not beat or beat.get("emotion") == "resolve")
                  and (not line.get("_response") or (line["_response"] == "steady"
                       and script.get("settle_style") == radio_reassure.SETTLE_STYLE)))
    if ((supportive or (settling and not line.get("_response") and not insight))
            and mode == "scene" and not (body or undertone or recall or influence or pair_cue)
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_handoff", "_entrance"))
            and not any(intentional(p) or disguised(p) for p in local)):
        cue = radio_reassure.AFTER[settling] if settling else radio_reassure.CUES[reassurance["tone"]]
        parts = radio_attunement.serious([p for i, p in enumerate(base) if i != optional_local])
        if settling:
            parts = [_VOICE if p == voice else p for p in parts]
        for note in local:
            if note not in parts and len(" ".join(parts+[note, cue])) <= 250:
                parts.append(note)
        if len(" ".join(parts+[cue])) <= 250:
            result = dict(line, direction=" ".join(parts+[cue]), _expressive=True)
            if settling:
                result["_sound_settle"] = settling
            else:
                result["_sound_support"] = reassurance
            return result
    if (mode == "scene" and (original.get("sound_beat") or {}).get("side") and not body
            and space != "telephone" and not line.get("_wait") and not line.get("_interrupted")
            and line.get("_handoff") not in ("cut_in", "pickup") and line.get("_entrance") != "stop"
            and line.get("_response") not in ("weigh", "hesitate")
            and not any(intentional(p) or disguised(p) for p in local)):
        returning = radio_startle.return_reading(original, script, beat)
        if returning:
            mood, options = returning
            required = [p for i, p in enumerate(base) if i != optional_local]
            for cue in options:
                for parts in (base, required):
                    if len(" ".join(parts+[cue])) <= 250:
                        return dict(line, direction=_direction(parts+[cue], voice),
                                    _sound_return=mood, _expressive=True)
    check = (original.get("checked_anger") or {}).get("kind")
    if (script.get("checked_anger_style") == radio_hurt.CHECK_STYLE and check in radio_hurt.CHECKS
            and mode == "scene" and space != "telephone" and plain(rethink_local) == radio_hurt.CHECK_NOTE
            and not (body or carry or undertone or listening or insight or pair_cue or influence or recall)
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_entrance", "_response", "_handoff"))
            and (not beat or (beat.get("stage") in ("begin", "carry", "rise")
                              and (beat.get("emotion") == "anger" or beat.get("role") == "anger")))):
        # Keep the voice lock and diction. Replace generic rising anger, don't layer it.
        cue, _ = radio_hurt.check_reading(original["checked_anger"])
        parts = [_VOICE if p == voice else p for p in base] + [cue]
        if len(" ".join(parts)) <= 250:
            result = dict(line, direction=" ".join(parts), _expressive=True, _checked_anger=check)
            result.pop("checked_anger", None)
            return result
    if (recall and recall.kind in radio_confessor.KINDS and mode == "scene" and space != "telephone"
            and not (body or carry or impulse or undertone or listening or pair_cue or influence)):
        reading = radio_rethink.confession(script, original, line, beat, actor, recall)
        if reading:
            cue = radio_rethink.performance(reading["kind"], "", actor)
            parts = [_VOICE if p == voice else p for p in base if plain(p) not in radio_confessor.ADMISSIONS]
            parts.append(cue)
            if len(" ".join(parts)) <= 250:
                result = dict(line, direction=" ".join(parts), _expressive=True, _rethink=reading)
                result.pop("_response", None)
                result.pop("rethink", None)
                return result
    if (mode == "scene" and original.get("private_exchange") and space != "telephone"
            and not (body or beat or carry or impulse or undertone or listening or pair_cue or influence)
            and (not insight or (original.get("insight") or {}).get("kind") == "tell")
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_entrance", "_response", "_handoff"))
            and not any(intentional(p) for p in local)):
        privacy = radio_privacy.cue(script, original, " ".join(local))
        if privacy:
            parts = base + [p for p in local if p not in base]
            ambient = radio_soundscape.voice(line, original, script)
            if ambient == "crowd" and original["private_exchange"]["kind"] == "hold":
                parts.append("Uğultuda yanındakinin duyacağı kadar net konuş.")
            elif ambient:
                parts.append(radio_soundscape.CUES[ambient])
            parts.append(privacy)
            if len(" ".join(parts)) <= 250:
                result = dict(line, direction=_direction(parts, voice), _expressive=True,
                              _privacy=original["private_exchange"]["kind"])
                if ambient:
                    result["_ambient"] = ambient
                return result
    if (mode == "scene" and space != "telephone" and not (body or carry or undertone or insight or pair_cue
            or impulse or influence or listening or (beat or {}).get("source") == "exchange")
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_handoff", "_entrance", "_response",
                                              "_expressive", "_identity_protected"))
            and not any(intentional(p) for p in local)):
        cue = radio_contact_reply.instruction(script, original, previous, members)
        if cue:
            parts = base + [p for p in local if p not in base] + [cue]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=_direction(parts, voice), _expressive=True)
    if (influence and mode == "scene" and not (body or undertone or insight)
            and listening in (None, "take_in")
            and not any(intentional(p) for p in local)
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_entrance", "_yield_floor",
                                              "_offer_sentence", "_finish_sentence", "_handoff", "_response"))):
        cue = radio_influence.READINGS[influence].cue
        parts = radio_attunement.serious(base)+[p for p in local if p not in base]+[cue]
        if len(" ".join(parts)) <= 250:
            return dict(line, direction=_direction(parts, voice), _expressive=True, _influence=influence)
    if effort:
        recovery = original["physical_beat"]["stage"] == "recovery"
        cue = effort.recovery if recovery else effort.onset
        combined = radio_physical.combined_cue(script, original, beat)
        if combined:
            mood, cue = combined
        # Keep diction before optional local details. Don't repeat a copied
        # instruction to stand up or arrive when the actor is recovering.
        parts = base[:voice_end] + [cue]
        if combined and len(" ".join(parts)) > 250:
            # Keep the full identity reminder, fitting only whole actor-card sentences.
            parts = [voice, cue]
            for sentence in base[:voice_end-1]:
                if len(" ".join(parts + [sentence])) <= 250:
                    parts.insert(-2, sentence)
        if radio_physical.posture(original["physical_beat"]):
            if not combined and len(original["text"].split()) < 3:
                parts[-1] = {
                    "rise": "Kalkışta sesin hafifçe toplansın. Kısa sözü bölme.",
                    "rise_brisk": "Kalkıp hızlanırken soluğun kısalsın. Kısa sözü bölme.",
                    "brisk": "Hızlı adımda soluğun kısalsın. Kısa sözü bölme.",
                    "sit": "Otururken sesin gevşesin. Kısa sözü bölme, iç çekme.",
                }[original["physical_beat"]["shape"]]
            projection = radio_distance.CUES.get((original.get("projection") or {}).get("kind"))
            if projection and len(" ".join(parts + [projection])) <= 250:
                parts.append(projection)
        for part in base[voice_end:] + local:
            if part in parts:
                continue
            if len(" ".join(parts + [part])) <= 250:
                parts.append(part)
        if len(" ".join(parts)) <= 250:
            result = dict(line, direction=" ".join(parts), _expressive=True, _effort=True)
            if combined:
                result["_effort_feeling"] = mood
            return result
    if (body and script.get("tears_style") == radio_physical.TEARS_STYLE
            and radio_physical.held_reading(original["physical_beat"])
            and not line.get("_interrupted") and line.get("_handoff") not in ("cut_in", "pickup")
            and not any(intentional(p) for p in local)):
        # Place the acting note before optional diction notes. Never reissue
        # an onset instruction copied by the writer onto the recovery.
        recovery = original["physical_beat"]["stage"] == "recovery"
        cue = body.recovery if recovery else body.onset
        prefix = base[:base.index(voice)+1]
        if len(" ".join(prefix + [cue])) > 250:
            cue = ("Sesi yavaşça durult, ritmine dön." if recovery else
                   "Sesin bir kez hafif titresin, sonra durulsun. Net söyle.")
        parts = prefix + [cue]
        if len(" ".join(parts)) <= 250:
            for part in base[len(prefix):] + local:
                if (part not in parts and not radio_physical.is_restraint(part)
                        and len(" ".join(parts + [part])) <= 250):
                    parts.append(part)
            return dict(line, direction=" ".join(parts), _expressive=True, _held_tears=True)
    if (script.get("spontaneous_style") == radio_interplay.SPONTANEOUS_STYLE
            and mode == "scene" and not (body or carry or impulse or insight or undertone)
            and not any(intentional(p) for p in local)):
        entrance = line.get("_entrance")
        if entrance in radio_interplay.QUICK_MS or (line.get("_yield_floor") and not line.get("_response")):
            note = radio_interplay.CUES.get(entrance, radio_interplay.YIELD_CUE)
            if script.get("anticipation_style") == radio_interplay.ANTICIPATION_STYLE:
                note = radio_interplay.AFTER_END.get(entrance, radio_interplay.PASS_CUE)
                if (not entrance and script.get("floor_style") == radio_interplay.FLOOR_STYLE
                        and line.get("_release_cue") in radio_interplay.RELEASE.values()):
                    note = line["_release_cue"]
                if line.get("_entry_window_ms"):
                    note = radio_interplay.ENTRY_NOTES.get(entrance, note)
            parts = base + [p for p in local if p not in base] + [note]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=_direction(parts, voice), _expressive=True)
    shared = line.get("_offer_sentence") or line.get("_finish_sentence")
    if (shared in radio_completion.READINGS and script.get("completion_style") in radio_completion.STYLES
            and mode == "scene" and not (body or carry or line.get("_wait") or line.get("_interrupted"))
            and not any(intentional(p) for p in local)):
        part = radio_completion.READINGS[shared]
        cue = part.opening if line.get("_offer_sentence") else part.ending
        parts = [_VOICE if p == voice else p for i, p in enumerate(base) if i != optional_local]
        if len(" ".join(parts+[cue])) <= 250:
            for note in local:
                if (not radio_completion.DIRECTED.search(plain(note)) and note not in parts
                        and len(" ".join(parts+[note, cue])) <= 250):
                    parts.append(note)
            return dict(line, direction=" ".join(parts+[cue]), _expressive=True)
    if line.get("_entrance") == "stop" or line.get("_response") in ("weigh", "hesitate"):
        # The speaker can react to an earlier sound and still catch the other
        # actor's last syllable. Never trade the last word of a cue for space.
        cue = (radio_interplay.CUES["stop"] if line.get("_entrance") == "stop"
               else PLAYS[line["_response"]].cue)
        reaction = radio_startle.instruction(original, script)
        if optional_local is not None and len(" ".join(base+[cue, reaction or ""])) > 250:
            base.pop(optional_local)
        for part in [cue, reaction, *local]:
            if part and part not in base and len(" ".join(base+[part])) <= 250:
                base.append(part)
        return dict(line, direction=_direction(base, voice), _expressive=True)
    if (script.get("distance_style") == radio_distance.STYLE and mode == "scene"
            and not body and not line.get("_interrupted") and not line.get("_wait")
            and line.get("_handoff") not in ("cut_in", "pickup") and not any(intentional(p) for p in local)
            and original.get("action_frame") != "reported" and original.get("space") != "telephone"):
        projection = (original.get("projection") or {}).get("kind")
        cue = radio_distance.CUES.get(projection)
        if cue and len(" ".join(base+[cue])) <= 250:
            base.append(cue)
            if projection != "near":
                line = dict(line, _expressive=True)
    if (mode == "scene" and not body and not line.get("_wait") and not line.get("_interrupted")
            and not any(intentional(p) for p in local)):
        surprise = radio_startle.instruction(original, script)
        if (surprise and script.get("reaction_style") == radio_startle.STYLE and optional_local is not None
                and len(" ".join(base+[surprise])) > 250):
            base.pop(optional_local)
        if surprise and len(" ".join(base+[surprise])) <= 250:
            return dict(line, direction=" ".join(base+[surprise]), _expressive=True)
    release = (listening == "release" and (beat or {}).get("stage") == "release"
               and not beat.get("unresolved"))
    if (listening and previous and mode == "scene" and not (body or undertone)
            and (not insight or listening in radio_listener.NEWS)
            and (not carry or release)
            and impulse in (None, "surprise") and not line.get("_interrupted") and not line.get("_wait")
            and line.get("_handoff") not in ("pickup", "cut_in", "quick_answer")
            and (line.get("_response") in (None, "shock", "search", "decide", "check")
                 or (listening in ("reassure", "support") and line.get("_response") == "steady")
                 or (listening == "receive" and line.get("_response") == "absorb"))
            and original.get("action_frame") != "reported" and not any(intentional(p) for p in local)):
        cue = radio_listener.CUES[listening]
        # Give the listener one playable intention without repeating it as a
        # second pause or speaking the direction as part of the answer.
        parts = [p for i, p in enumerate(base) if i != optional_local]
        form = (original.get("intake") or {}).get("form")
        if script.get("intake_style") == radio_listener.INTAKE_STYLE and form in radio_listener.INTAKES:
            # No simultaneous 'hold your breath', generic inflection or extra pause.
            focused = [_VOICE if p == voice else p for p in parts]
            focused.extend(p for p in local if p not in focused and not re.fullmatch(
                r"(?:sasir|saskinlikla sor|hayretle sor|duyduguna sasir)", plain(p)))
            focused.append(radio_listener.INTAKES[form])
            if len(" ".join(focused)) <= 250:
                return dict(line, direction=" ".join(focused), _expressive=True, _intake=form)
        if listening in radio_listener.BEATS:
            # One intention and one breath. Keep the actor card, age, accent
            # and diction even when a longer local note would crowd them out.
            focused = [_VOICE if p == voice else p for p in parts] + [cue]
            if len(" ".join(focused)) <= 250:
                for part in local:
                    if (re.search(r"\b(?:son\w*|telaffuz\w*|vurgu\w*|hece\w*|okunus\w*)\b", plain(part))
                            and not re.search(r"\b(?:soluk\w*|nefes\w*|es ver|bir an|durak\w*)\b", plain(part))
                            and part not in focused and len(" ".join(focused+[part])) <= 250):
                        focused.append(part)
                return dict(line, direction=" ".join(focused), _expressive=True)
        if len(" ".join(parts+[cue])) <= 250:
            parts.append(cue)
            for part in (local if listening == "disbelief" else local[1:]):
                if part not in parts and len(" ".join(parts+[part])) <= 250:
                    parts.append(part)
            return dict(line, direction=_direction(parts, voice), _expressive=True)
    if (script.get("rethink_style") in radio_rethink.STYLES and mode == "scene"
            and (original.get("face_reaction") or {}).get("opening") != "harsh"
            and not (body or carry or impulse or insight or undertone or listening)
            and not (attuned and attuned not in radio_reaction.ADAPTIVE and script["rethink_style"] == radio_rethink.STYLE)
            and not any(intentional(p) for p in local)
            and not radio_habits.in_disguise(script, previous, original)):
        reading = radio_rethink.direction(script, original, line, beat, rethink_local, space, actor,
                                          address=address, recall=recall)
        if reading:
            cue = radio_rethink.performance(reading["kind"], " ".join(local), actor)
            parts = base + [p for p in local if p not in base]
            thinking = reading["kind"] in radio_rethink.THOUGHTS
            if reading["kind"] == "reconsider":
                # Replace only the short writer tag. Keep identity, diction and other local notes.
                parts = [p for p in parts if plain(p) != plain(radio_rethink.RECALL_NOTE)]
            if reading["kind"] in radio_rethink.CONCESSIONS:
                # Keep the character's full voice reminder. A whole-line
                # anger cue would fight the softer end of the same take.
                parts = [_VOICE if p == voice else p for p in parts if not radio_rethink.redundant_note(p)]
            elif reading["kind"] in (*radio_rethink.REMORSE, *radio_rethink.APOLOGY_REPLIES):
                parts = [_VOICE if p == voice else p for p in radio_attunement.serious(parts)]
            elif thinking and beat and reading["kind"] != "reconsider":
                parts.append(radio_emotion.note(beat))
            if reading["kind"] in radio_rethink.RESTARTS and len(" ".join(parts+[cue])) > 250:
                cue = radio_rethink.BRIEF_RESTART[reading["kind"]]
            parts.append(cue)
            if len(" ".join(parts)) <= 250:
                directed = dict(line, direction=_direction(parts, voice), _expressive=True, _rethink=reading)
                if reading["kind"] in radio_rethink.RESTARTS:
                    # A resumed script already stores this decision. Keep the take identical to its first run.
                    directed.pop("rethink", None)
                if thinking:
                    # The search happens inside this line, not before the first word.
                    directed.pop("_response", None)
                return directed
    if (mode == "scene" and space != "telephone" and script.get("gaze_style") == radio_face.GAZE_STYLE
            and original.get("averted_gaze") and not (body or carry or impulse or insight or undertone
                                                     or listening or pair_cue or influence or recall)
            and line.get("_response") in (None, "search")
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_entrance", "_handoff", "_yield_floor"))
            and not any(intentional(p) for p in local)):
        reason = original["averted_gaze"]["reason"]
        reading = radio_face.GAZES[reason]
        if not beat or (beat.get("emotion") == reading.mood and beat.get("stage") in ("begin", "carry", "rise")):
            parts = [_VOICE if p == voice else p for p in base]
            parts += [p for p in local if p not in parts]
            direction = radio_face.gaze_direction(reading, parts, local, radio_distance.CUES["near"])
            if direction:
                result = dict(line, direction=direction, _expressive=True, _gaze=reason)
                result.pop("_response", None)
                return result
    if (mode == "scene" and space != "telephone" and script.get("face_style") == radio_face.STYLE
            and original.get("face_reaction") and not (body or carry or impulse or insight or undertone
                                                       or listening or pair_cue or influence or recall)
            and not any(line.get(k) for k in ("_wait", "_interrupted", "_response", "_entrance", "_handoff"))
            and not any(intentional(p) for p in local)
            and not (beat and (beat["stage"] in ("held", "peak") or beat.get("source") in ("news", "exchange", "mask")))):
        note = original["face_reaction"]
        turn = radio_face.turn_for(script, note)
        # A specific turn carries its own opening. Keep the actor card and
        # diction but don't repeat the same local direction in the prompt.
        parts = [_VOICE if p == voice else p for i, p in enumerate(base) if not turn or i != optional_local]
        parts += [p for p in local if p not in parts and (not turn or plain(p) != plain(turn.start))]
        habits = radio_habits.clean(actor.get("speech"))
        parts.append(radio_face.cue(note, turn, measured=habits.get("pace") == "ölçülü", anger=habits.get("anger")))
        direction = " ".join(parts)
        if len(direction) <= 250:
            return dict(line, direction=direction, _expressive=True, _face=note["expression"])
    if (mode == "scene" and original.get("emotion_arc")
            and not (body or impulse or insight or undertone or listening or address)
            and not any(intentional(p) for p in local)
            and not radio_habits.in_disguise(script, previous, original)):
        key = radio_line_arc.reading(script, original, line, beat, " ".join(local))
        if key:
            # Keep diction, identity and the scene objective. One trajectory
            # replaces a whole-line instruction to play only the end feeling.
            parts = [_VOICE if p == voice else p for p in base]
            parts += [p for p in local if p not in parts]
            parts.append(radio_line_arc.cue(key, actor))
            direction = " ".join(parts)
            if len(direction) <= 250:
                return dict(line, direction=direction, _expressive=True, _played_arc=key)
    change = radio_pacing.reading(script, original)
    reception = radio_disclosure.reception(script, original, beat)
    if (change in radio_disclosure.LABELS and previous and mode == "scene"
            and not (body or carry or undertone or listening)
            and (not (impulse or beat) or reception and impulse in (None, "surprise"))
            and not any(line.get(k) for k in ("_interrupted", "_wait", "_entrance", "_response", "_handoff"))
            and not any(intentional(p) for p in local) and not protected(previous, original)):
        # Replace the generic discovery note. Keep the voice card and local diction intact.
        cue, _ = radio_disclosure.performance(script, original)
        parts = [(_VOICE if reception and p == voice else p) for p in base]
        parts += [p for p in local if p not in base] + [cue]
        if len(" ".join(parts)) <= 250:
            result = dict(line, direction=_direction(parts, _VOICE if reception else voice), _expressive=True)
            if reception:
                result["_reception"] = reception
            return result
    if (mode == "scene" and original.get("hurt") and not (body or carry or impulse or insight or undertone
            or listening or address) and not any(intentional(p) for p in local)):
        phase = radio_hurt.reading(script, original, line, previous, beat, heard, " ".join(local), members)
        if phase:
            parts = base + [p for p in local if p not in base] + [radio_address.HURT[phase].cue]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=_direction(parts, voice), _expressive=True, _hurt=phase)
    if (mode == "scene" and original.get("affection") and not (body or carry or impulse or insight or undertone
            or listening) and not any(intentional(p) for p in local)):
        cue = radio_affection.reading(script, original, line, previous, beat, members)
        if cue:
            parts = base + [p for p in local if p not in base] + [cue]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=_direction(parts, voice), _expressive=True, _affection=True)
    returning = radio_rejoin.reading(script, original)
    if (returning and previous and mode == "scene"
            and not (body or carry or impulse or insight or undertone or listening)
            and not any(line.get(key) for key in ("_interrupted", "_wait", "_entrance", "_response", "_handoff"))
            and not any(intentional(p) for p in local)
            and (not address or (address["form"] == "samimi" and address["reply"]))
            and (beat or {}).get("source") != "exchange"):
        # Replace generic timing advice only. Do not drop an authored ending
        # or change the actor card just to fit this optional cue.
        parts = base + [p for p in local if p not in base] + [radio_rejoin.RETURNS[returning].cue]
        if len(" ".join(parts)) <= 250:
            return dict(line, direction=_direction(parts, voice))
    if (mode == "scene" and not (body or carry or impulse or insight or undertone)
            and not any(intentional(p) for p in local) and (beat or {}).get("source") != "exchange"):
        kind = radio_soundscape.voice(line, original, script)
        # A warm or formal reply still has to reach the listener in a noisy place.
        reserve = [radio_address.performance(address).cue] if address else []
        if kind and len(" ".join(base+[radio_soundscape.CUES[kind]]+reserve)) <= 250:
            base.append(radio_soundscape.CUES[kind])
            line = dict(line, _expressive=True, _ambient=kind)
    if (body and not line.get("_interrupted") and line.get("_handoff") not in ("cut_in", "pickup")
            and not any(intentional(p) for p in local)):
        # Give the actor one physical intention, without a competing genre,
        # automatic tempo or a generic instruction to speak in one breath.
        cue = body.onset if original["physical_beat"]["stage"] == "onset" else body.recovery
        if len(" ".join(base + [cue])) <= 250:
            base.append(cue)
            for part in local:
                if part not in base and len(" ".join(base + [part])) <= 250:
                    base.append(part)
            return dict(line, direction=" ".join(base))
    if (script.get("smile_style") == radio_smile.STYLE and original.get("smile_hint")
            and mode == "scene" and space != "telephone" and not pair_cue
            and not (body or carry or impulse or insight or undertone or listening or change or attuned)
            and not any(intentional(p) for p in local)):
        cue = radio_smile.reading(script, original, line, " ".join(local), beat, previous, heard, actor, address)
        if cue:
            parts = base + [p for p in local if p not in base] + [cue]
            if len(" ".join(parts)) <= 250:
                directed = dict(line, direction=_direction(parts, voice), _expressive=True, _smile=original["smile_hint"])
                if original.get("_shared_smile"):
                    directed["_shared_smile"] = original["_shared_smile"]
                return directed
    if attuned and not (impulse or listening or change or line.get("_ambient")):
        # A direct response replaces the stock familiar/formal cue. Preserve
        # all local acting and pronunciation instructions or leave it out.
        parts = base + [p for p in local if p not in base] + [radio_reaction.ATTUNED[attuned].cue]
        if len(" ".join(parts)) <= 250:
            return dict(line, direction=_direction(parts, voice), _expressive=True, _reply_shape=attuned)
    natural = script.get("breath_style") == radio_breath_plan.DYNAMIC
    sentence = script.get("sentence_style") == radio_sentence.STYLE and original.get("phrase_intent")
    breath_candidate = natural and (beat or original.get("phrase_intent") == "excited")
    available = ((sentence or breath_candidate) and mode == "scene" and space != "telephone" and not pair_cue
                 and not (attuned or listening or change or impulse or body or insight or undertone)
                 and not (address and (address.get("rapport") or address.get("rebuild")
                                       or address.get("relation") or not address.get("reply")))
                 and not intentional(original["direction"]) and not radio_habits.in_disguise(script, previous, original))
    if available and sentence and not carry:
        phrase = radio_sentence.reading(script, original, line, beat, " ".join(local), actor)
        if phrase:
            info, cue, focus = phrase
            parts = base + [p for p in local if p not in base] + [cue]
            if len(" ".join(parts)) <= 250:
                result = dict(line, direction=_direction(parts, voice), _expressive=True, _sentence=info)
                if natural and info["kind"] == "excited":
                    air = radio_breath_plan.reading(original, line, beat, " ".join(local), excited=True)
                    if air and len(" ".join(parts+[air[1]])) <= 250:
                        result.update(direction=_direction(parts+[air[1]], voice), _breathing=air[0])
                if focus:
                    result["word_focus"] = focus
                return result
    if available and breath_candidate:
        air = radio_breath_plan.reading(original, line, beat, " ".join(local))
        if air and (not carry or air[0] == "release"):
            # One recovery cue. Retain age, accent, diction and authored directions.
            parts = [_VOICE if p == voice else p for p in base]
            parts += [p for p in local if p not in parts] + [air[1]]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=" ".join(parts), _breathing=air[0], _expressive=True)
    aftermath = (beat and beat.get("source") == "exchange" and not line.get("_wait")
                 and not line.get("_interrupted") and not line.get("_handoff") and not line.get("_response")
                 and not any(intentional(p) for p in local))
    if impulse or aftermath or address or insight or undertone:
        # One intention instead of stacking generic answer, feeling and habit cues.
        reply = radio_outburst.reading(script, previous, original, impulse, space=space)
        if reply:
            parts = base + [radio_outburst.REPLIES[reply].cue]
            parts += [p for p in local if p not in parts]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=_direction(parts, voice), _expressive=True, _outburst_reply=reply)
        if undertone:
            cue = undertone.cue
            guarded = radio_subtext.guarded_delivery(original, script)
            kind = (original.get("perception") or {}).get("kind")
            tag = None
            if undertone is radio_perception.READINGS[radio_perception.HEARD_DENIAL]:
                tag = "_heard_denial"
            elif undertone is radio_perception.GUARDED.get(kind):
                tag = "_guarded_reply"
            elif undertone is radio_perception.EXPOSED.get(kind):
                tag = "_exposure"
            elif undertone is radio_perception.UNSAID.get(kind):
                tag = "_heard_unsaid"
            elif undertone is radio_perception.HIDDEN_DOUBT.get(kind):
                tag = "_hidden_doubt"
            elif undertone is radio_perception.CHALLENGES.get(kind):
                tag = "_challenge"
            elif original.get("undertone_manner") == radio_subtext.CONCEALED:
                tag = "_concealed"
            elif guarded:
                tag = "_deception"
            elif undertone is radio_subtext.mixed(original.get("undertone"), original.get("undertone_manner")):
                tag = "_mixed"
            if tag:
                parts = base + [p for p in local if p not in base]
                if len(" ".join(parts + [cue])) <= 250:
                    result = dict(line, direction=_direction(parts + [cue], voice), _expressive=True)
                    result[tag] = kind if tag in ("_hidden_doubt", "_challenge") else True
                    if guarded and tag in ("_concealed", "_deception"):
                        result["_deception"] = guarded["tone"]
                    return result
                if len(" ".join(parts)) <= 250:
                    return dict(line, direction=_direction(parts, voice))
                cue = ""
        elif insight:
            cue = insight.cue
        elif address:
            cue = radio_address.performance(address).cue
            if address.get("rapport") or address.get("rebuild"):
                # Never make room for optional warmth by losing a local direction.
                parts = base + [p for p in local if p not in base]
                if len(" ".join(parts + [cue])) <= 250:
                    tag = ({"_trust_form": address.get("event", address["form"])} if address.get("rebuild")
                           else {"_rapport": address["rapport"]})
                    return dict(line, direction=_direction(parts + [cue], voice), **tag)
                if len(" ".join(parts)) <= 250:
                    return dict(line, direction=_direction(parts, voice))
                cue = ""
        else:
            cue = radio_impulse.CUES[impulse] if impulse else radio_emotion.note(beat)
        if cue and len(" ".join(base+[cue])) <= 250:
            base.append(cue)
            for part in local:
                if part not in base and len(" ".join(base+[part])) <= 250:
                    base.append(part)
            directed = dict(line, direction=_direction(base, voice))
            if not address and not insight:
                directed["_expressive"] = True
            return directed
    # Replace generic answer directions instead of piling conflicting notes
    # on a performance. Keep the actor's voice, articulation and local intent.
    if (script.get("reply_style") == radio_reaction.REPLY_STYLE and previous and pair
            and space != "telephone" and not (beat or body or carry or listening or change)
            and not any(line.get(k) for k in ("_interrupted", "_wait", "_entrance", "_response", "_handoff",
                                              "_expressive", "_identity_protected"))
            and not any(original.get(k) for k in ("projection", "perception", "physical_beat", "undertone",
                                                  "insight", "turn_return", "subtext", "trust", "sound_reply"))
            and original.get("emotion") in (None, "neutral")
            and not any(intentional(p) for p in local)
            and not intentional(previous.get("direction"))
            and not radio_habits.in_disguise(script, previous, original)):
        focus = (script.get("contact_reply_style") == radio_contact_reply.STYLE
                 and radio_address.listener(previous, script.get("cast") or {}, members) == slot
                 and radio_address.listener(original, script.get("cast") or {}, members) == previous["speaker"])
        shape = radio_reaction.reply_shape(previous, original, " ".join(local), focus=focus)
        if shape:
            parts = base + [p for p in local if p not in base] + [radio_reaction.READINGS[shape].cue]
            if len(" ".join(parts)) <= 250:
                return dict(line, direction=_direction(parts, voice), _reply_shape=shape)
    priority = []
    if line.get("_interrupted"):
        priority.append("Son hece net, düşünce yarım kalsın.")
    response = PLAYS.get(line.get("_response"))
    note = response.cue if response else NOTES.get(line.get("_handoff"), "")
    if line.get("_entrance") in radio_interplay.CUES and script.get("interplay_style") == radio_interplay.STYLE:
        note = radio_interplay.CUES[line["_entrance"]]
        if line.get("_entry_window_ms"):
            note = radio_interplay.ENTRY_NOTES.get(line["_entrance"], note)
    if not note and previous and mode == "scene" and not line.get("_wait"):
        if previous["speaker"] == "N" or previous.get("perspective", "scene") != "scene":
            note = "Anıdan o ana dön, karşındakine seslen."
        elif previous["speaker"] != slot:
            reply = dict(original, direction=line["_local_cue"]) if "_local_cue" in line else original
            note = RESPONSES[classify(previous, reply)][1]
    if (tone and not line.get("_handoff") and not line.get("_response") and not line.get("_wait")
            and not line.get("_interrupted") and not any(intentional(p) for p in local)):
        scene_cue = radio_genre.cue(tone, original, beat, " ".join(local))
        if scene_cue and len(" ".join(base+[scene_cue])) <= 250:
            note = scene_cue
    # Replace only a generic reply cue. Reserve room for diction, identity,
    # the local objective and specific reactions, including urgent entries.
    rhythm = None
    masked = radio_habits.in_disguise(script, previous, original)
    specific = (script.get("scene_flow_style") == radio_scene_flow.STYLE and mode == "scene"
                and radio_scene_flow.intent(" ".join(local)) in ("worry", "resolve", "awe", "surprise", "play"))
    if specific and not (response or line.get("_handoff") or line.get("_entrance") or beat or line.get("_wait")):
        # A question about a threat is not necessarily a calm or curious question.
        note = ""
    if (script.get("rhythm_style") == radio_habits.RHYTHM_STYLE and mode == "scene"
            and not specific
            and not (masked or carry or body or line.get("_response") or line.get("_handoff")
                     or line.get("_interrupted") or line.get("_wait") or line.get("_entrance"))
            and not any(intentional(p) for p in local)
            and (not previous or previous["speaker"] == "N"
                 or previous.get("perspective") == "narration"
                 or classify(previous, original) in ("reply", "answer", "follow_up", "certain"))):
        rhythm = radio_habits.rhythm(actor, original, beat)
        if rhythm:
            actor_cue = radio_habits.RHYTHMS[rhythm][0]
            if len(" ".join(base+[actor_cue])) <= 250:
                note = actor_cue
            else:
                rhythm = None
    if (change in radio_pacing.CUES and previous and mode == "scene"
            and not (masked or carry or body or listening or impulse)
            and not any(line.get(k) for k in ("_interrupted", "_wait", "_entrance", "_response", "_handoff"))
            and not any(intentional(p) for p in local)
            and not protected(previous, original)
            and (beat or {}).get("source") != "exchange"):
        # Keep the actor card and local direction complete. Only replace a generic reply note.
        parts = base + [p for p in local if p not in base] + [radio_pacing.CUES[change]]
        if len(" ".join(parts)) <= 250:
            return dict(line, direction=_direction(parts, voice))
    # Reserve a complete alternate before the generic reply. The scene commits
    # it only if the partner can play the other half of the same exchange.
    if (pair_cue and mode == "scene" and rhythm in (None, "measured", "flowing", "brisk")
            and not (masked or carry or body or impulse or beat or listening or attuned or insight or undertone)
            and not any(line.get(k) for k in ("_interrupted", "_wait", "_entrance", "_response", "_handoff",
                                              "_expressive", "_identity_protected", "_yield_floor"))
            and not any(intentional(p) for p in local)):
        parts = base + [p for p in local if p not in base]
        if rhythm:
            # Preserve a brisk actor's pace without telling them to answer immediately.
            pace = radio_habits.PACE[radio_habits.clean(actor["speech"])["pace"]]
            if pace not in parts:
                parts.append(pace)
        parts.append(pair_cue)
        if len(" ".join(parts)) <= 250:
            line = dict(line, _pair_option=_direction(parts, voice))
    if note:
        priority.append(clauses(note)[0])
    feeling = clauses(radio_emotion.note(beat)) if beat and beat.get("source") != "exchange" else []
    if carry:
        if (beat.get("emotional_memory") and line.get("_response") == "absorb"
                and beat.get("source") == "news"):
            priority, note = [], ""  # The news cue already plays the intake and recovery.
        elif line.get("_handoff") not in ("pickup", "cut_in") and not line.get("_response"):
            priority, note = [], ""
        elif (beat.get("unresolved") or beat.get("emotional_memory")) and line.get("_response") == "confirm":
            note = ""  # Preserve "Cevabını savun", drop "ayrıntıda rahatla".
        if len(" ".join(base+feeling)) > 250:
            feeling = [radio_emotion.label(beat).replace(" → ", " ardından ") + "."]
        if not beat.get("emotional_memory") or len(" ".join(base+feeling)) <= 250:
            base += feeling
        feeling = []
    if (script.get("voice_style") == STYLE and mode == "scene" and not line.get("_interrupted")
            and line.get("_response") not in SHORT_REPLIES
            and original.get("emotion") != "neutral" and not any(intentional(p) for p in local)):
        kind = radio_phrasing.intention(line["text"], " ".join(local), beat, line.get("_response"))
        if kind and not (kind == "news" and (beat or {}).get("emotional_memory")):
            cue = radio_phrasing.CUES[kind]
            timing = priority if line.get("_handoff") in ("pickup", "cut_in") else []
            if len(" ".join(base+timing+[cue])) <= 250:
                # One playable direction replaces competing emotion and reply instructions.
                priority, feeling, note = timing+[cue], [], ""
    breath = []
    if (script.get("breath_style") in radio_breath_plan.STYLES and not (carry or body or impulse or masked)
            and not any(line.get(k) for k in ("_interrupted", "_wait", "_entrance", "_response", "_handoff"))
            and not any(intentional(p) for p in local)
            and not re.search(r"\b(?:tek nefeste|soluksuz|hizlan\w*|duraksamadan)\b", plain(note))
            and (beat or {}).get("emotion") not in ("anger", "fear", "urgency")):
        cue = radio_breath_plan.direction(original, mode, natural=natural)
        if cue:
            breath.append(cue)
    # Keep a full instruction or omit it. Cutting the last word can reverse a negation.
    for part in priority + local[:1] + feeling + breath + local[1:] + clauses(note)[1:]:
        if part not in base and len(" ".join(base+[part])) <= 250:
            base.append(part)
    if (not rhythm and not masked and script.get("speech_style") == radio_habits.STYLE
            and actor.get("speech") and mode == "scene"
            and original.get("action_frame") != "reported"
            and not line.get("_wait") and not (script.get("turn_style") == EXCHANGE_STYLE
                                               and line.get("_response") in ("search", "decide", "repair"))
            and not carry and not line.get("_interrupted") and line.get("_handoff") not in ("pickup", "cut_in")
            and not any(intentional(p) for p in local)
            and not (beat and (beat.get("stage") in ("held", "carry", "peak") or beat.get("from_emotion")
                               or beat.get("source") in ("news", "mask")))):
        partner = None
        if (not modern_address and pair and previous and previous["speaker"] not in (slot, "N")
                and previous.get("perspective", "scene") == "scene"):
            partner = previous.get("character")
        habit = radio_habits.cue(actor["speech"], (beat or {}).get("emotion", original.get("emotion")),
                                 partner, " ".join(base))
        if habit and habit not in base and len(" ".join(base+[habit])) <= 250:
            base.append(habit)
    directed = dict(line, direction=_direction(base, voice))
    if disguised(original.get("direction")) or intentional(original.get("direction")):
        directed["_identity_protected"] = True
    if any(intentional(p) for p in local):
        directed["_expressive"] = True
    return directed
