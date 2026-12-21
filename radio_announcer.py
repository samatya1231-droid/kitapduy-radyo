"""Programme continuity. The presenter never becomes a character in the play."""
import hashlib
import json
import re

from pilot_qa import QualityMismatch, _INTEGER, _ORDINAL, _spoken_integer
from pilot_gemini import speak

SR = 24000
VOICES = ("Alnilam", "Gacrux", "Sadaltager", "Achird", "Sulafat", "Iapetus", "Vindemiatrix", "Erinome")
DIRECTION = ("Usta Türk radyo sunucusu. İstanbul Türkçesi, sıcak ve tok ses. "
             "Kitap ile Duy arasında minicik dur. Duy sözcüğünü tek hecede, D harfi net, sonuna ses eklemeden söyle. ")


def direction(kind):
    if kind == "intro":
        return DIRECTION + "Merak uyandır. Sunduğun eserin adından önce ve sonra bir vuruş dur."
    return DIRECTION + "Oyunun duygusunu sürdür. Bölümün ardından biraz dur, içten vedalaş."


def speech_text(text):
    # Separate the two words for performance while keeping the written brand in metadata.
    return text.replace("KitapDuy Radyo Tiyatrosu", "Kitap, Duy… Radyo Tiyatrosu")


def checked_line(value, limit=80):
    if not isinstance(value, str) or not value.isprintable() or len(value) > limit:
        raise ValueError(f"Anons bilgisi en çok {limit} karakterlik tek bir satır olmalı.")
    return value.strip()


def _heading(value):
    # Do not double an episode suffix supplied by the screenwriter.
    ordinal = rf"(?:(?:{'|'.join(_ORDINAL)})\s+)*(?:{'|'.join(_ORDINAL.values())})"
    suffix = rf"(?:bölüm\s*\d+|(?:\d+\.?|{ordinal})\s+bölüm)"
    return re.sub(rf"(?:^|\s+|\s*[-–—:·|,(]\s*){suffix}[.)]*$", "", value.strip(), flags=re.I).strip()


def programme(book, script, episode, continues, voices, *, prelude=""):
    number = _INTEGER.sub(_spoken_integer, f"{episode}. bölüm").split(" bölüm")[0]
    first, sep, rest = book.lstrip("\ufeff \t\r\n").partition("\n")
    title = first.strip().lstrip("# ").strip()
    # Prefer a standalone book heading over the title of this instalment.
    if (not sep or not rest.lstrip(" \t").startswith(("\r", "\n")) or not 1 <= len(title) <= 100
            or len(title.split()) > 14 or title.endswith((".", "…", ":", ";", ","))
            or title.startswith(("—", "–", "-", "“")) or re.match(r"^(?:bölüm\b|\d+\.?\s*bölüm\b)", title, re.I)):
        title = script["title"]
    title = (_heading(title) or _heading(script["title"]) or script["title"].strip()).rstrip(".").strip()
    name = title if title.endswith(("!", "?")) else title + "."
    part = ("İ" if number.startswith("i") else number[0].upper()) + number[1:] + " bölüm"
    lead = checked_line(prelude).rstrip(".…")
    invitation = f" {lead}…" if lead else ""
    farewell = ("Bir sonraki bölümde, yine KitapDuy Radyo Tiyatrosu’nda buluşmak üzere."
                if continues else "KitapDuy Radyo Tiyatrosu’nu dinlediğiniz için teşekkürler.")
    voice = next(v for v in VOICES if v not in voices.values())
    return dict(title=title, episode=episode, voice=voice, continues=bool(continues), theme=script.get("theme", "dram"),
                intro=f"KitapDuy Radyo Tiyatrosu sunar.{invitation} {name} {part}.",
                outro=f"{name} {part} sona erdi. {farewell}")


def record(info, state, voice_model, text_model, word_check, save, verify_take):
    """Each take can be resumed independently. Never promote a technical-only take to verified."""
    audio = {}
    for kind, label in (("intro", "Açılış"), ("outro", "Kapanış")):
        text = info[kind]
        style = direction(kind)
        signature = hashlib.sha256(json.dumps([text, style, info["voice"], voice_model]).encode()).hexdigest()
        path = state / f"anons-{kind}.pcm"
        receipt = path.with_suffix(".ok")
        pending = state / f"anons-{kind}-{signature}.pending"
        if path.is_file() and receipt.is_file():
            pcm = path.read_bytes()
            stamp = signature + hashlib.sha256(pcm).hexdigest()
            saved = receipt.read_bytes()
            if pcm and (saved == (stamp+"w").encode() or not word_check and saved == (stamp+"t").encode()):
                audio[kind] = pcm
                continue
        for attempt in (1, 2):
            if pending.is_file():
                print(f"{label} anonsu yeniden doğrulanıyor.", flush=True)
                pcm = pending.read_bytes()
            else:
                print(f"{label} anonsu seslendiriliyor (deneme {attempt}).", flush=True)
                pcm = speak(speech_text(text), style, info["voice"], voice_model)
            try:
                verify_take(pcm, text, text_model, word_check, pending)
            except QualityMismatch:
                if attempt == 2:
                    raise
                continue
            save(path, pcm)
            stamp = signature + hashlib.sha256(pcm).hexdigest()
            save(receipt, (stamp + ("w" if word_check else "t")).encode())
            audio[kind] = pcm
            break
    return info, audio


def signature_music(theme, title, kind, frames):
    """Frame the show with the same arrangement on the pilot and the studio export."""
    import numpy as np
    from radio_score import TARGET_RMS, _decode_stem_file, motif
    if theme == "polisiye":
        from radio_chamber import SCORE
        source = _decode_stem_file(SCORE / "trace.flac")
        if frames <= len(source):
            clip = (source[:frames] if kind == "intro" else source[-frames:]).copy()
            fade = min(SR, frames//4)
            ramp = np.sin(np.linspace(0, np.pi/2, fade))**2
            clip[:fade] *= ramp[:, None]
            clip[-fade:] *= ramp[::-1, None]
            clip *= TARGET_RMS / max(np.sqrt(np.mean(clip**2)), 1e-6)
            return clip
    return motif(theme, title, kind, frames/SR)


def bookend_music(bus, theme, title, intro_frames, outro_start):
    """Only replace the music under the announcer. Leave all dialogue and effects untouched."""
    import numpy as np
    for side, region in (("intro", bus[:intro_frames]), ("outro", bus[outro_start:])):
        clip = signature_music(theme, title, side, len(region))
        # Crossfade to the existing scene music inside the one-second speech guard.
        n = min(SR//2, len(region))
        blend = np.linspace(0, 1, n, dtype=np.float32)[:, None]
        if side == "intro":
            clip[-n:] = clip[-n:]*(1-blend) + region[-n:]*blend
        else:
            clip[:n] = clip[:n]*blend + region[:n]*(1-blend)
        region[:] = clip


def lay(pair, kind, stems, locations):
    """Reserve whole milliseconds around the play in the pilot and lossless master."""
    import numpy as np
    _, audio = pair
    samples = np.frombuffer(audio[kind], dtype="<i2").astype(np.float32)
    active = samples[np.abs(samples) > 240]
    if not len(active):
        raise ValueError("Anons kaydı sessiz.")
    samples *= min(3000 / np.sqrt(np.mean(active**2)), 24000 / np.max(np.abs(samples)))
    first = stems[0].frames
    length = ((len(samples) + 23) // 24) * 24 + 2 * SR
    stems[1].mix_pcm(first + SR, samples.round().astype("<i2").tobytes())
    info = pair[0]
    if info["theme"] != "kapali":
        bed = signature_music(info["theme"], info["title"], kind, length).mean(axis=1)
        # Keep the pilot's theme out of the lossless voice stem for future remixes.
        bed *= min(620 / max(np.sqrt(np.mean(bed**2)), 1e-6), 8000 / max(np.max(np.abs(bed)), 1e-6))
        stems[2].mix_pcm(first, bed.round().astype("<i2").tobytes())
    for stem in stems:
        stem.pad_to(first + length)
    locations.append(("none", length))
    return length


def separate(meta, signal):
    """Keep the presenter outside all actor processing, room sound and dialogue timing."""
    info = meta.get("announcements")
    if not info:
        return meta, signal, None
    a, b = info["intro_frames"], info["outro_frames"]
    if not (a > 0 and b > 0 and a % 24 == b % 24 == 0 and a+b < len(signal)):
        raise ValueError("Anons süreleri kayıtla eşleşmiyor.")
    takes = []
    for take in meta["takes"]:
        moved = dict(take)
        for edge in ("start", "end"):
            moved[edge] -= a
            moved[edge+"_ms"] -= a // 24
        moved["bounds"] = [[u-a, v-a] for u, v in take["bounds"]]
        takes.append(moved)
    return dict(meta, takes=takes), signal[a:-b], (signal[:a], signal[-b:])
