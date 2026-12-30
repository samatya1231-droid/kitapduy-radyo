"""Programme continuity. The presenter never becomes a character in the play."""
import hashlib
import json
import re

from pilot_qa import QualityMismatch, _INTEGER, _ORDINAL, _spoken_integer
from pilot_gemini import speak

SR = 24000
LEGACY_IDENT = "kitapduy-v1"
IDENT = "kitapduy-v2"
# Lead-in and release belong to the version on the dry master.
IDENT_TIMING = {LEGACY_IDENT: (2950 * 24, 4450 * 24), IDENT: (3460 * 24, 5900 * 24)}
VOICES = ("Alnilam", "Gacrux", "Sadaltager", "Achird", "Sulafat", "Iapetus", "Vindemiatrix", "Erinome")
DIRECTION = ("Usta Türk radyo sunucusu. İstanbul Türkçesi, sıcak ve tok ses. "
             "Kitap ile Duy arasında minicik dur. Duy sözcüğünü tek hecede, D harfi net, sonuna ses eklemeden söyle. ")


def direction(kind):
    if kind == "intro":
        return DIRECTION + "Merak uyandır. Sunduğun eserin adından önce ve sonra bir vuruş dur."
    return ("Usta Türk radyo sunucusu. İstanbul Türkçesi, sıcak ve tok ses. "
            "Kitapduy tek bir marka adı. Üç heceyi tek nefeste bağla, ortasında durma. "
            "Oyunun duygusunu sürdür. Bölümün ardından biraz dur, içten vedalaş.")


def speech_text(text):
    if not text.startswith("KitapDuy Radyo Tiyatrosu sunar."):
        return text.replace("KitapDuy Radyo Tiyatrosu", "Kitapduy Radyo Tiyatrosu")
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
    title = first.strip()
    label = re.match(r"^(?:#{1,6}\s+|(?:eser|kitap)(?:\s+adı)?\s*:\s*)", title, re.I)
    if label:
        title = title[label.end():].strip()
    # Prefer a standalone book heading over the title of this instalment.
    standalone = label or re.match(r"^[ \t]*(?:\r?\n|(?:yazar|yazan)\s*:)", rest, re.I)
    if (not sep or not standalone or not 1 <= len(title) <= 100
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
    return dict(title=title, episode=episode, voice=voice, continues=bool(continues), theme=script.get("theme") or "dram",
                ident=IDENT if script.get("theme") != "kapali" else None,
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


def _orchestral_music(theme, title, kind, frames, duck, continues):
    """Overlap an uncut signature with a seamless, book-stable arrangement under the host."""
    import numpy as np
    from radio_profiles import GENRES
    from radio_score import _decode_stem_file, seed
    from radio_chamber import SCORE

    opening = kind == "intro"
    cadence = "intro" if opening else ("continues" if continues else "final")
    phrase = _decode_stem_file(SCORE / IDENT / (cadence + ".flac"))
    if frames < len(phrase):
        raise ValueError("Jenerik için yeterli süre ayrılmamış.")
    genre = theme if theme in GENRES else "dram"
    source = _decode_stem_file(SCORE / IDENT / (genre + ".flac"))
    # Begin on the same subdivision on every episode, answer on the opposite
    # half of the four-bar loop. Indexing creates a copy of the cached stem.
    shift = round((seed(IDENT, title.casefold(), genre) % 32) * len(source) / 32)
    start = round(2.60 * SR) if opening else 0
    end = frames if opening else frames - len(phrase) + round(.85 * SR)
    if not opening:
        shift += len(source) // 2
    bed = source[(shift + np.arange(end-start)) % len(source)]
    fade_in = min(len(bed)//2, round((1.25 if opening else .85) * SR))
    fade_out = min(len(bed)//2, round((.90 if opening else 1.35) * SR))
    bed[:fade_in] *= np.sin(np.linspace(0, np.pi/2, fade_in))[:, None]**2
    bed[-fade_out:] *= np.cos(np.linspace(0, np.pi/2, fade_out))[:, None]**2
    bed *= .16 if duck is None else np.clip(duck[start:end, None], .12, .30)
    music = np.zeros((frames, 2), dtype=np.float32)
    music[start:end] = bed
    at = 0 if opening else frames - len(phrase)
    music[at:at+len(phrase)] += .57 * phrase
    return music


def programme_music(theme, title, kind, frames, *, duck=None, ident=None, continues=False):
    """Keep the same four-note figure across books. Only the bed follows the genre."""
    import numpy as np
    from radio_score import _decode_stem_file
    from radio_chamber import SCORE
    if theme == "kapali":
        return np.zeros((frames, 2), dtype=np.float32)
    if ident not in IDENT_TIMING:
        return signature_music(theme, title, kind, frames)
    if kind not in ("intro", "outro"):
        raise ValueError("Anons türü geçersiz.")
    if ident == IDENT:
        return _orchestral_music(theme, title, kind, frames, duck, continues)
    lead, tail = IDENT_TIMING[LEGACY_IDENT]
    phrase = _decode_stem_file(SCORE / f"kitapduy-{kind}.flac")
    if frames < len(phrase):
        raise ValueError("Jenerik için yeterli süre ayrılmamış.")
    opening = kind == "intro"
    start = lead - SR//2 if opening else 0
    end = frames if opening else frames - tail + SR
    bed = signature_music(theme, title, kind, end-start)
    music = np.zeros((frames, 2), dtype=np.float32)
    # Keep an even musical signature in all scenes, even under a deliberate
    # cut to silence. Speech ducking still follows the host on the genre bed.
    gain = .18 if duck is None else duck[start:end, None]
    music[start:end] = bed * gain
    if opening:
        music[:len(phrase)] += .55 * phrase
    else:
        music[-len(phrase):] += .55 * phrase
    return music


def bookend_music(bus, theme, title, intro_frames, outro_start, *, ident=None, duck=None, scale=1.0, continues=False):
    """Only replace the music under the announcer. Leave all dialogue and effects untouched."""
    import numpy as np
    for side, section in (("intro", slice(None, intro_frames)), ("outro", slice(outro_start, None))):
        region = bus[section]
        env = None if duck is None else duck[section]
        clip = programme_music(theme, title, side, len(region), duck=env, ident=ident, continues=continues) * scale
        # Crossfade to the existing scene music inside the one-second speech guard.
        n = min(SR//2, len(region))
        blend = np.linspace(0, 1, n, dtype=np.float32)[:, None]
        if side == "intro":
            clip[-n:] = clip[-n:]*(1-blend) + region[-n:]*blend
        else:
            clip[:n] = clip[:n]*blend + region[:n]*(1-blend)
        region[:] = clip


def programme_audio(pair, kind):
    """Return separate, equal-length presenter and stereo music tracks."""
    import numpy as np
    info, audio = pair
    samples = np.frombuffer(audio[kind], dtype="<i2").astype(np.float32)
    active = samples[np.abs(samples) > 240]
    if not len(active):
        raise ValueError("Anons kaydı sessiz.")
    samples *= min(3000 / np.sqrt(np.mean(active**2)), 24000 / np.max(np.abs(samples)))
    ident = info.get("ident") if info["theme"] != "kapali" else None
    before, after = IDENT_TIMING.get(ident, (SR, SR))
    lead = before if kind == "intro" else SR
    tail = after if kind == "outro" else SR
    # Never cut a word to fit a fixed music duration.
    voice = np.pad(samples/32768, (lead, tail + (-len(samples) % 24)))
    bed = programme_music(info["theme"], info["title"], kind, len(voice), ident=ident,
                          continues=info.get("continues", False))
    return voice, bed


def lay(pair, kind, stems, locations):
    """Reserve whole milliseconds around the play in the pilot and lossless master."""
    import numpy as np
    voice, bed = programme_audio(pair, kind)
    length = len(voice)
    first = stems[0].frames
    stems[1].mix_pcm(first, (voice*32768).round().astype("<i2").tobytes())
    # Keep music out of the lossless voice stem for future remixes.
    mono = bed.mean(axis=1)
    if pair[0].get("ident") not in IDENT_TIMING:
        mono *= min(.019 / max(np.sqrt(np.mean(mono**2)), 1e-6), .24 / max(np.max(np.abs(mono)), 1e-6))
    stems[2].mix_pcm(first, np.clip(mono*32768, -32768, 32767).round().astype("<i2").tobytes())
    for stem in stems:
        stem.pad_to(first + length)
    locations.append(("none", length))
    return length


def _brand_parts(signal):
    """Separate phrases at real quiet only. Consonants stay attached to their vowels."""
    import numpy as np
    hop = SR // 200
    blocks = signal[:len(signal)//hop*hop].reshape(-1, hop)
    if not len(blocks) or not np.isfinite(blocks).all():
        return []
    quiet = (np.mean(blocks**2, axis=1) < .0035**2) & (np.max(abs(blocks), axis=1) < .016)
    runs = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    gaps = [(int(i)*hop, int(j)*hop) for i,j in runs if j-i >= 19]
    parts = []
    for (_,b),(c,_) in zip(gaps, gaps[1:]):
        if parts and c-b < .06*SR and b-parts[-1][1] <= .13*SR:
            parts[-1] = parts[-1][0], c
        else:
            parts.append((b,c))
    return parts


def _phonetics(clip):
    """Compare two short reads by this presenter, independently of loudness."""
    import numpy as np
    # Time-normalized band energies. A matching pause length alone proves nothing.
    voiced = np.flatnonzero(abs(clip) > np.max(abs(clip))*.065)
    if len(voiced) and voiced[-1]-voiced[0] > 1000:
        clip = clip[voiced[0]:voiced[-1]+1]
    starts = np.linspace(0, len(clip)-720, 14).round().astype(int)
    frames = np.stack([clip[i:i+720] for i in starts])
    power = np.abs(np.fft.rfft(frames*np.hanning(720), axis=1))**2
    bands = np.add.reduceat(power, [3, 8, 14, 21, 30, 42, 57, 78, 110, 155, 210], axis=1)
    spec = np.log(bands + .001*bands.max() + 1e-9)
    spec -= spec.mean(axis=1, keepdims=True)
    return spec / np.maximum(1e-8, np.linalg.norm(spec, axis=1, keepdims=True))


def _similarity(x, y):
    import numpy as np
    # Permit up to two analysis frames of articulation drift in either direction.
    match = x @ y.T
    match[np.abs(np.subtract.outer(np.arange(len(x)), np.arange(len(y)))) > 2] = -1
    return float(min(match.max(axis=0).mean(), match.max(axis=1).mean()))


def join_signoff(opening, closing, info):
    """Repair only an unambiguous split in the closing ident, never the title or intro."""
    import numpy as np
    if (not info.get("intro", "").startswith("KitapDuy Radyo Tiyatrosu")
            or info.get("outro", "").count("KitapDuy Radyo Tiyatrosu") != 1):
        return closing, None
    intro, outro = _brand_parts(opening), _brand_parts(closing)
    if len(intro) < 3 or not 0 < intro[1][0]-intro[0][1] <= .2*SR:
        return closing, None
    def signature(voice, parts):
        (a,b),(c,d),(e,f) = parts
        if not (.18*SR <= b-a <= .56*SR and .12*SR <= d-c <= .52*SR and f-e > .45*SR):
            return None
        return [_phonetics(voice[a:b]), _phonetics(voice[c:d]), _phonetics(voice[e:e+SR//3])]
    ref = signature(opening, intro[:3])
    if ref is None:
        return closing, None
    candidates = []
    for i in range(max(1, len(outro)-6), len(outro)-2):
        parts = outro[i:i+3]
        (a,b),(c,d),(e,f) = parts
        if not (.22*SR < c-b < .70*SR and e-d < .6*SR):
            continue
        test = signature(closing, parts)
        if test is not None:
            similarities = [_similarity(x,y) for x,y in zip(ref, test)]
            if min(similarities) >= .68 and np.mean(similarities) >= .79:
                if a-outro[i-1][1] >= .14*SR and e-d >= .18*SR:
                    candidates.append((a,b,c,e))
    if len(candidates) != 1:
        return closing, None
    a,b,c,e = candidates[0]
    (first,last),(next_start,stop),(after,_) = intro[:3]
    if first < 70*24 or after-stop < 120*24:
        return closing, None
    # Reuse the contiguous brand reading from the same presenter. Only tighten
    # verified quiet in its middle. The music clock and opening remain untouched.
    start, resume = a-70*24, e-80*24
    width = 10*24
    cut = max(0, next_start-last-40*24)
    mid = last+10*24
    brand = np.concatenate((opening[first-70*24:mid], opening[mid+cut:stop+100*24]))
    gap = resume-start-len(brand)
    if gap <= 0 or np.max(abs(closing[start-width:start+width])) > .008:
        return closing, None
    fade = np.linspace(0, 1, width)
    result = closing.copy()
    result[start:] = 0
    result[start:start+len(brand)] = brand
    result[start:start+width] *= fade
    result[start:start+width] += closing[start:start+width]*(1-fade)
    end = start+len(brand)
    result[end-width:end] *= 1-fade
    result[end:-gap] = closing[resume:]
    result[end:end+width] *= fade
    return result, dict(brand_gap_ms=(c-b)//24, kept_ms=(next_start-last-cut)//24,
                        removed_ms=gap//24, source="intro")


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
