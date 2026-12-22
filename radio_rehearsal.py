"""Build one book's cast references from verified takes before the main recording."""

import base64
from collections import defaultdict
import hashlib
from html import escape
import io
import json
import re
import wave

from pilot_gemini import NARRATOR_DELIVERY, compose_direction
from pilot_qa import QualityMismatch
from radio_reaction import plain
from radio_voice import emotional_take, role

VERSION = "cast-v1"
PAGE = "karakter-provasi.html"
LABELS = {"scene": "Diyalog", "narration": "Anlatım", "inner": "İç ses"}
# Neutral Turkish probes never enter the script, timeline, or episode audio.
PROBES = (
    "Bugün erkenden çıktım. Yol boyunca denizi seyrettim.",
    "Biraz sonra güneş açtı. Bahçeden kuş sesleri geliyordu.",
)
DELIVERY = {
    "scene": "Karşındakiyle sakin ve doğal konuş. Sesin dolgun olsun, sözcükleri net bitir.",
    "narration": "Dinleyiciye doğal konuşma gücünde, sakin ve dolgun bir sesle anlat.",
    "inner": "Kendi kendine düşün. Sözcükleri net ve doğal söyle.",
}


def candidate(line):
    from radio_identity import protected
    return (not emotional_take(line) and not protected(line) and 4 <= len(line["text"].split()) <= 21
            and len(line["text"]) <= 160 and not re.search(r"[!?…]", line["text"])
            and not re.search(r"\b(?:fisilda\w*|bagir\w*|haykir\w*|aglay\w*|soluklan\w*|panik\w*)\b",
                              plain(line.get("direction"))))


def plan(takes, refs):
    """Reorder work only. Preserve recording IDs, joint takes, and final playback order."""
    roles, selected, rest = {}, [], []
    for sn, ln, take in takes:
        for t in take.get("turns") or [take]:
            key = role(t)
            part = roles.setdefault(key, {"speaker": t["speaker"], "samples": [], "count": 0})
            part["count"] += 1
        if take.get("turns"):
            rest.append((sn, ln, take))
            continue
        key = role(take)
        part = roles[key]
        if (key not in refs and candidate(take)
                and len(part["samples"]) < 2
                and all(plain(text) != plain(take["text"]) for _, text in part["samples"])):
            part["samples"].append((f"{sn:02d}-{ln:02d}", take["text"]))
            selected.append((sn, ln, take))
        else:
            rest.append((sn, ln, take))
    return roles, selected, rest


def _probe_key(folder, number, line, direction, voice, model):
    name, mode = role(line)
    key = hashlib.sha256(name.encode()).hexdigest()
    path = folder / f"{key}-{number}.pcm"
    receipt = path.with_suffix(".status")
    signature = hashlib.sha256(json.dumps(
        [VERSION, name, mode, voice, model, direction, line["text"]], ensure_ascii=False
    ).encode()).hexdigest()
    return path, receipt, signature


def _probe(folder, number, line, direction, voice, model, text_model, speak, verify, save):
    # Fixed slots per character, not per perspective or retry. Even a rejected
    # spoken sample consumes its slot. A service outage may resume verification.
    path, receipt, signature = _probe_key(folder, number, line, direction, voice, model)
    if path.is_file():
        data = path.read_bytes()
        if data[:64] != signature.encode():
            raise ValueError("Prova kaydı bu karakterin ses ayarlarıyla eşleşmiyor.")
        pcm = data[64:]
    elif receipt.exists():
        raise ValueError("Prova sesi eksik. Önceki kayıtları geri yükleyin.")
    else:
        pcm = speak(line["text"], direction, voice, model)
        save(path, signature.encode() + pcm)
    digest = hashlib.sha256(signature.encode()+pcm).hexdigest()
    if receipt.is_file():
        status = receipt.read_text(encoding="ascii")
        if status == "ok:"+digest:
            return pcm
        if status == "reject:"+digest:
            return None
        raise ValueError("Prova kaydının bütünlüğü doğrulanamadı.")
    try:
        verify(pcm, line["text"], text_model, transcribe=True, second_opinion=True)
    except QualityMismatch:
        save(receipt, ("reject:"+digest).encode())
        return None
    save(receipt, ("ok:"+digest).encode())
    return pcm


def _probe_direction(script, slot, mode):
    actor = script["cast"].get(slot, {})
    return compose_direction(actor.get("delivery", NARRATOR_DELIVERY), DELIVERY[mode],
                             actor.get("vocal_persona", ""))


def restore_cast(script, coach, folder):
    """Rebuild the in-memory comparison bank after a quota pause. Never request new audio."""
    if not coach.cast_check or not folder.is_dir():
        return
    slots = {role(t): t["speaker"] for scene in script["scenes"] for t in scene["lines"]}
    for (name, mode), slot in slots.items():
        voice = coach.recording["voices"][slot]
        direction = _probe_direction(script, slot, mode)
        for number, text in enumerate(PROBES):
            line = dict(character=name, speaker=slot, perspective=mode, text=text)
            path, receipt, signature = _probe_key(folder, number, line, direction, voice, coach.recording["model"])
            if not path.is_file() or not receipt.is_file():
                continue
            data = path.read_bytes()
            if (data[:64] == signature.encode() and len(data) > 64 and len(data)%2 == 0
                    and receipt.read_bytes() == b"ok:" + hashlib.sha256(data).hexdigest().encode()):
                coach.cast_check.learn((name, mode), data[64:])


def _card(key, status, pcm):
    name, mode = key
    audio = ""
    if pcm:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, 24000, 0, "NONE", ""))
            f.writeframes(pcm)
        src = base64.b64encode(buf.getvalue()).decode("ascii")
        audio = f'<audio controls preload="none" src="data:audio/wav;base64,{src}"></audio>'
    return (f'<article><h2>{escape(name)} · {LABELS[mode]}</h2><p>{status}</p>'
            f'{audio}</article>')


def rehearse(script, coach, roles, folder, text_model, speak, verify, save):
    """Use the same cast, delivery and model as production. Freeze only stable pairs."""
    folder.mkdir(exist_ok=True, parents=True)
    spent = defaultdict(int)
    cards = []
    data = script.setdefault("voice_profiles", {"model": coach.recording["model"], "voices": {}})
    # A character may appear both in dialogue and narration. Give dialogue
    # priority and never borrow the narrator's acoustic profile for a scene.
    for key, part in sorted(roles.items(), key=lambda p: (list(LABELS).index(p[0][1]), -p[1]["count"])):
        name, mode = key
        if key in coach.refs:
            cards.append(_card(key, "Serinin onaylı ses profili kullanıldı.", None))
            continue
        slot = part["speaker"]
        voice = coach.recording["voices"][slot]
        direction = _probe_direction(script, slot, mode)
        sample = None
        if part["samples"]:
            sample = (coach.state / (part["samples"][0][0]+".pcm")).read_bytes()
        # Two consistent readings are required. If two already disagree,
        # another reading may establish a majority, never force a match.
        while not coach.reference(key) and spent[name] < len(PROBES):
            number = spent[name]
            spent[name] += 1
            line = dict(character=name, speaker=slot, perspective=mode, text=PROBES[number])
            pcm = _probe(folder, number, line, direction, voice, coach.recording["model"],
                         text_model, speak, verify, save)
            if pcm:
                sample = sample or pcm
                coach.learn(pcm, [line])
        ref = coach.reference(key)
        if ref:
            coach.refs[key] = ref
            entry = data["voices"].setdefault(voice, {"name": name})
            if entry["name"] != name:
                raise ValueError("Ses profili başka bir karaktere ait.")
            entry[mode] = ref
        status = ("Ses profili doğrulandı." if ref else
                  "Yeterli uyum bulunamadı. Kayıtlı oyuncu sesi korunuyor.")
        cards.append(_card(key, status, sample))
    page = """<!doctype html><html lang="tr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KitapDuy Radyo · Karakter provası</title><style>
body{margin:auto;padding:28px 18px;max-width:690px;background:#091b20;color:#fff5de;font:16px/1.55 system-ui}
small{letter-spacing:.16em;color:#9dd6c9}h1{font:2.2rem Georgia;margin:.5em 0}
article{padding:18px;margin:14px 0;border-radius:16px;background:#142e30;border:1px solid #335252}
h2{font-size:1.08rem;color:#ffcf85;margin:0}p{color:#bdd6d1}audio{width:100%}
</style><body><small>KİTAPDUY RADYO</small><h1>Karakter provası</h1>
<p>Her rol için uygun bir kayıt varsa buradan dinleyebilirsin. Ek deneme cümleleri bölümde yer almaz.</p>"""
    save(folder / PAGE, (page+"".join(cards)+"</body></html>").encode())
    script["rehearsed"] = True
    print(f"Karakter provası · {len(roles)} rol ve anlatım biçimi, {sum(spent.values())} ek prova kaydı. "
          f"{len(set(roles) & set(coach.refs))} ses profili hazır.", flush=True)
