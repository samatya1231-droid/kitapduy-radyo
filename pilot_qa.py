"""Local PCM checks and optional independent Turkish speech transcription."""

import array
import base64
import difflib
import http.client
import io
import json
import os
import re
import sys
import time
import unicodedata
import uuid
import wave
from contextvars import ContextVar

from pilot_gemini import DEFAULT_TEXT_MODEL, TRANSCRIPT_MODELS, generate_content
import radio_wordmarks


class QualityMismatch(RuntimeError):
    """The recording should be regenerated."""

    def __init__(self, *args, expected_word="", heard_word="", expected_span="", expected_index=None):
        super().__init__(*args)
        self.expected_word = expected_word
        self.heard_word = heard_word
        self.expected_span = expected_span
        self.expected_index = expected_index


class _GroqUnavailable(RuntimeError):
    def __init__(self, reason, cooldown=60, *, category=None):
        super().__init__(reason)
        self.cooldown = cooldown
        self.category = category


_groq_retry_at = 0.0
_groq_formats = {}
gemini_only = ContextVar("gemini_only", default=False)


def _bad_request(response):
    """Classify only known error categories. Never log the response or request."""
    raw = response.read(4097)
    try:
        value = json.loads(raw) if len(raw) <= 4096 else None
    except (ValueError, RecursionError):
        value = None
    error = value.get("error") if isinstance(value, dict) else None
    if isinstance(error, dict):
        detail = " ".join(str(error.get(k, "")) for k in ("code", "param", "message")).lower()
        for terms, category, label in (
            (("billing", "payment", "credit", "spend limit"), "account", "hesap limiti"),
            (("permission", "blocked", "restricted", "not allowed", "disabled"), "access", "erişim kısıtı"),
            (("decommissioned", "deprecated", "model_not_found"), "model", "model kullanım dışı"),
            (("timestamp", "granularit"), "format", "kelime zamanları"),
            (("response_format", "verbose_json"), "format", "yanıt biçimi"),
            (("multipart", "boundary", "form-data"), "form", "form biçimi"),
            (("audio", "decode", "file", "wav", "codec"), "audio", "ses dosyası"),
            (("model", "whisper"), "unknown", "model"),
            (("language",), "language", "dil"),
            (("invalid_request_error",), "unknown", "istek parametresi"),
        ):
            if any(term in detail for term in terms):
                cooldown = float("inf") if category in ("account", "access") else 60
                return _GroqUnavailable("HTTP 400 / " + label, cooldown, category=category)
    return _GroqUnavailable("HTTP 400")


def _groq_transcript(wav, key, model="whisper-large-v3", *, timestamps=True):
    if not key.isascii() or not key.isprintable():
        raise _GroqUnavailable("geçersiz kimlik bilgisi", float("inf"))

    boundary = uuid.uuid4().hex
    body = bytearray()
    fields = [("model", model), ("language", "tr"), ("response_format", "verbose_json" if timestamps else "json")]
    if timestamps:
        fields.append(("timestamp_granularities[]", "word"))
    for name, value in fields:
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="replik.wav"\r\n'
                'Content-Type: audio/wav\r\n\r\n'.encode())
    body.extend(wav)
    body.extend(f'\r\n--{boundary}--\r\n'.encode())
    # HTTPSConnection sends exactly one request and never follows a redirect.
    connection = http.client.HTTPSConnection("api.groq.com", timeout=45)
    try:
        connection.request("POST", "/openai/v1/audio/transcriptions", body=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}",
        })
        response = connection.getresponse()
        status = response.status
        if status in (401, 403, 404):
            raise _GroqUnavailable(f"HTTP {status}", float("inf"))
        if status == 400:
            raise _bad_request(response)
        if status in (408, 413, 429, 498) or 500 <= status <= 599:
            raise _GroqUnavailable(f"HTTP {status}")
        if status != 200:
            raise RuntimeError(f"Groq ses dökümü isteği reddedildi (HTTP {status}).")
        raw = response.read(65537)
    except (OSError, http.client.HTTPException):
        raise _GroqUnavailable("bağlantı hatası") from None
    finally:
        connection.close()
    if len(raw) > 65536:
        raise _GroqUnavailable("beklenmeyen yanıt boyutu")
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError):
        raise _GroqUnavailable("geçersiz servis yanıtı") from None
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise _GroqUnavailable("eksik servis yanıtı")
    transcript = radio_wordmarks.Transcript(result)
    transcript.model = model
    if not timestamps:
        transcript.marks = None
    return transcript


def _groq_dialogue(wav, key):
    """One compatible retry for an explicitly rejected model or response format."""
    default = "whisper-large-v3"
    turbo = "whisper-large-v3-turbo"
    model = _groq_formats.get("model", default)
    timed = _groq_formats.get("timed", True)
    try:
        if model == default and timed:
            return _groq_transcript(wav, key)
        return _groq_transcript(wav, key, model, timestamps=timed)
    except _GroqUnavailable as exc:
        if exc.category == "format" and timed:
            timed = False
            print(f"Groq ({exc}). Aynı ses sade JSON ile denetleniyor.", flush=True)
        elif exc.category == "model" and model == default:
            model = turbo
            print(f"Groq ({exc}). Aynı ses Whisper Turbo ile denetleniyor.", flush=True)
        else:
            raise
    result = _groq_transcript(wav, key, model, timestamps=timed)
    _groq_formats.update(model=model, timed=timed)
    return result


def _check_pcm(pcm, text):
    if not pcm or len(pcm) % 2:
        raise QualityMismatch("Ses boş veya 16 bit PCM örnekleri eksik.")
    if pcm.startswith((b"RIFF", b"RF64", b"OggS", b"fLaC", b"ID3")):
        raise QualityMismatch("Ham PCM yerine kapsayıcılı ses verisi geldi.")

    # The interface supplies signed little-endian 24 kHz mono PCM.
    # Its sample rate and channel count are not encoded in the bytes.
    duration = len(pcm) / 48000
    min_duration = max(0.15, sum(c.isalnum() for c in text) / 40)
    if duration < min_duration:
        raise QualityMismatch(f"Ses replik için fazla kısa ({duration:.2f} saniye).")

    # Check 20 ms windows. DC offset and isolated clicks must not make a
    # silent recording pass. Process a window at a time to bound memory.
    active_samples = 0
    clipped_samples = 0
    for offset in range(0, len(pcm), 960):
        samples = array.array("h", pcm[offset:offset + 960])
        if sys.byteorder != "little":
            samples.byteswap()
        if max(samples) - min(samples) >= 128:
            active_samples += len(samples)
            clipped_samples += sum(value >= 32760 or value <= -32760 for value in samples)
    if active_samples < 24000 * min_duration * 0.45:
        raise QualityMismatch("Kayıtta repliği karşılayacak kadar duyulabilir ses yok.")
    if clipped_samples > 0.5 * active_samples:
        raise QualityMismatch("Ses örneklerinin çoğu kayıt aralığının sınırında kesilmiş.")


_ONES = ("", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_TENS = ("", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan")
_SCALES = ("", "bin", "milyon", "milyar", "trilyon")
_ORDINAL = dict(zip(
    ("sıfır", *_ONES[1:], *_TENS[1:], "yüz", *_SCALES[1:]),
    ("sıfırıncı birinci ikinci üçüncü dördüncü beşinci altıncı yedinci sekizinci dokuzuncu "
     "onuncu yirminci otuzuncu kırkıncı ellinci altmışıncı yetmişinci sekseninci doksanıncı "
     "yüzüncü bininci milyonuncu milyarıncı trilyonuncu").split()))


def _spoken_integer(match):
    number = int(match["number"])
    words = []
    for index in range(len(_SCALES) - 1, -1, -1):
        group, number = divmod(number, 1000 ** index)
        if not group:
            continue
        hundreds, rest = divmod(group, 100)
        tens, ones = divmod(rest, 10)
        if hundreds:
            if hundreds > 1:
                words.append(_ONES[hundreds])
            words.append("yüz")
        if tens:
            words.append(_TENS[tens])
        if ones and not (index == 1 and group == 1):
            words.append(_ONES[ones])
        if index:
            words.append(_SCALES[index])
    if not words:
        words.append("sıfır")
    if match["ordinal"]:
        words[-1] = _ORDINAL[words[-1]]
    suffix = match["suffix"]
    if suffix:
        if words[-1] == "dört" and suffix[0] in "aeıioöuü":
            words[-1] = "dörd"
        words[-1] += suffix
    return " ".join(words)


# Keep dates, times, decimal fractions, identifiers and leading zeroes intact.
_INTEGER = re.compile(
    r"(?<!\w)(?<!\d[.,:/-])(?P<number>0|[1-9][0-9]{0,14})"
    r"(?:"
    r"'?(?P<suffix>n?[ıiuü]n|[dt][ae]n?|y?[aeıiuü]|yl[ae])(?!\w|[.,:/-]\d)"
    r"|(?P<ordinal>\.(?=\s+(?:bölüm|zil|kat|sıra|sayfa|cilt|gün|yıl|kez|sınıf|yüzyıl)\w*\b))"
    r"|(?!\w|[.,:/-]\d)"
    r")")

_VOWELS = "aeıioöuü"
_BACK_VOWELS = "aıou"
_VOICELESS = "fstkçşhp"
_FOUR_WAY = {"a": "ı", "ı": "ı", "e": "i", "i": "i", "o": "u", "u": "u", "ö": "ü", "ü": "ü"}
_VOCABLES = frozenset({
    "hıh", "hah", "hı", "hmm", "hım", "öf", "of", "uf", "ah", "eh", "oh", "ıh", "şş", "şşş",
})
_STUTTER_MARK = r"(?:[-–—…]|\.{2,})"
_STUTTER_ROOT = re.compile(
    rf"(?=(?<!\w)(?P<frag>[a-zçğıöşü]{{1,3}})"
    rf"(?P<sep>"
    rf"(?:[\s,.…–—-]+(?P=frag))*\s*{_STUTTER_MARK}\s*"
    rf"|(?:[\s,.…–—-]+(?P=frag))+[\s,.…–—-]+"
    rf")"
    rf"(?P<root>(?P=frag)[a-zçğıöşü]{{2,}})(?!\w))"
)
_COMMON_SHORT_WORDS = frozenset({
    "o", "bu", "şu", "ne", "ve", "de", "da", "ki", "mi", "mı", "mu", "mü",
    "ya", "bi", "bir", "ben", "sen", "biz", "siz", "ama", "hem", "ile", "ise", "idi",
})


def _normalize_text(text):
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({"I": "ı", "İ": "i", "’": "'", "ʼ": "'"})).lower()
    return text.translate(str.maketrans({"â": "a", "î": "i", "û": "u"}))


def _words(text):
    text = _normalize_text(text)
    text = re.sub(r"\bkitapduy(?= radyo tiyatrosu\b)", "kitap duy", text)
    # Preserve numeric signs and percentages, which change the spoken text.
    text = re.sub(r"(?<!\w)[−-](?=\d)", " eksi ", text)
    text = re.sub(r"\+(?=\d)", " artı ", text).replace("%", " yüzde ")
    text = _INTEGER.sub(_spoken_integer, text).replace("'", "")
    return re.findall(r"[^\W_]+", text)


def _primary_gemini_model(model):
    # Start with the faster transcriber on prepared shows. Keep the configured
    # default as a blind second opinion and respect explicit custom models.
    if gemini_only.get() and model == DEFAULT_TEXT_MODEL:
        return TRANSCRIPT_MODELS[1]
    return model


def _alternate_transcript_model(model, exclude_model=None):
    if exclude_model and model == exclude_model and model in TRANSCRIPT_MODELS:
        return next((candidate for candidate in TRANSCRIPT_MODELS if candidate != exclude_model), model)
    return model


def timed_transcription_available():
    """A narrator insert requires actual word times even after text QA passes."""
    return (not gemini_only.get() and bool(os.environ.get("GROQ_API_KEY", "").strip())
            and time.monotonic() >= _groq_retry_at and _groq_formats.get("timed", True))


def _transcript(wav, model, *, presenter=False):
    global _groq_retry_at
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not gemini_only.get() and key and time.monotonic() >= _groq_retry_at:
        try:
            if presenter:
                return _groq_transcript(wav, key, "whisper-large-v3-turbo", timestamps=False), "groq"
            return _groq_dialogue(wav, key), "groq"
        except _GroqUnavailable as error:
            _groq_retry_at = time.monotonic() + error.cooldown
            print(f"Groq ses dökümü kullanılamıyor ({error}). Kelime kontrolü Gemini ile sürüyor.", flush=True)
    if presenter:
        return _gemini_transcript(wav, _primary_gemini_model(model), presenter=True), "gemini"
    return _gemini_transcript(wav, _primary_gemini_model(model)), "gemini"


def _gemini_transcript(wav, model, *, review=False, exclude_model=None, presenter=False):
    selected = _alternate_transcript_model(model, exclude_model)
    instruction = ("Yalnızca kayıtta duyulan Türkçe sözleri aynen yaz. Sözcükleri "
                   "tamamlama veya düzeltme. Tekrarları koru. Nefes alma, iç çekme ve "
                   "kısa boğaz/gülüş seslerini yazıya geçirme. Giriş, yorum veya "
                   "konuşmacı etiketi ekleme. Hiç konuşma duyulmuyorsa [SES YOK] yaz.")
    if review:
        instruction = ("Türkçe konuşmayı kelimesi kelimesine yazıya geçir. Kişi ve olumsuzluk "
                       "eklerini dikkatle dinle. Kısa bağlaçları, soru eklerini ve kelime sonundaki "
                       "ünlüleri yalnızca duyduğun biçimde yaz. Söylenmeyen hiçbir şeyi ekleme, hataları "
                       "düzeltme. Nefes alma, iç çekme ve kısa boğaz/gülüş seslerini yazıya geçirme. "
                       "Konuşmacı adı veya açıklama ekleme. Duraklamalara etiket koyma. "
                       "Yalnız kaydın tamamında konuşma yoksa [SES YOK] yaz.")
    if presenter:
        instruction += (" Bu kısa bir radyo anonsu. Ayrı duyduğun kelimeleri bitiştirme. "
                        "Radyo adındaki sözcükleri ayrı yaz. Özel adlarda duyduğun sesi esas al.")
    response = generate_content(selected, {
        "contents": [{"role": "user", "parts": [
            {"text": instruction},
            {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode("ascii")}},
        ]}],
        "generationConfig": {"temperature": 0},
    }, transcription=True)
    try:
        parts = response["candidates"][0]["content"]["parts"]
        transcript = "".join(part["text"] for part in parts
                             if isinstance(part.get("text"), str) and not part.get("thought")).strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RuntimeError("Ses kontrol servisi kullanılabilir döküm döndürmedi.") from exc
    if not transcript:
        raise RuntimeError("Ses kontrol servisi boş döküm döndürdü.")
    # The requested bracketed silence marker sometimes surrounds spoken lines.
    # Keep literal spoken words ("ses yok") and reject a wholly silent recording.
    spoken = re.sub(r"\[SES YOK\]", " ", transcript, flags=re.IGNORECASE).strip()
    return spoken or "[SES YOK]"


def _recognition_audio(pcm, presenter, *, review=False):
    """Recognition copies only. A second pass can separate adjacent spoken words."""
    if presenter and review:
        import numpy as np
        samples = np.frombuffer(pcm, dtype="<i2")
        # Extend only existing pauses of 80–200 ms. Keep every original sample.
        blocks = samples[:len(samples)//240*240].reshape(-1, 240)
        silent = np.max(np.abs(blocks.astype(np.int32)), axis=1) < 680
        edges = np.flatnonzero(np.diff(np.r_[False, silent, False])).reshape(-1, 2)
        for a, b in reversed(edges):
            if a and b < len(silent) and 8 <= b-a <= 20:
                pos = ((a+b)//2)*480
                pcm = pcm[:pos] + b"\0\0"*3120 + pcm[pos:]
    if presenter or review:
        pcm = b"\0\0"*7200 + pcm + b"\0\0"*10800
    wav = io.BytesIO()
    with wave.open(wav, "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    return wav.getvalue()


def verify(pcm: bytes, text: str, model: str, *, transcribe: bool = True, second_opinion=False):
    """Raise QualityMismatch for bad audio or RuntimeError for unavailable STT."""
    if not isinstance(text, str) or not 1 <= len(text) <= 450 or not _words(text):
        raise ValueError("Replik 1–450 karakter olmalı ve okunabilir bir sözcük içermeli.")
    _check_pcm(pcm, text)
    if not transcribe:
        return
    if not model or not model.strip():
        raise ValueError("Kelime kontrolü için bir döküm modeli gerekli.")

    presenter = "kitapduy radyo tiyatrosu" in _normalize_text(text)
    audio = _recognition_audio(pcm, presenter)
    options = {"presenter": True} if presenter else {}
    transcript, provider = _transcript(audio, model, **options)
    try:
        _compare_transcript(text, transcript)
    except QualityMismatch as mismatch:
        if not second_opinion:
            raise
        if presenter:
            audio = _recognition_audio(pcm, True, review=True)
        elif provider == "gemini" and transcript.strip().upper() == "[SES YOK]":
            # The technical gate found signal. Give the blind second pass
            # quiet edges, even when the first word starts at sample zero.
            audio = _recognition_audio(pcm, False, review=True)
        if provider == "gemini":
            print("Döküm farklı. Aynı ses, metin paylaşılmadan tekrar denetleniyor.", flush=True)
            # If transcription is unavailable, propagate the provider error so
            # verify_take preserves pending PCM instead of synthesizing again.
            first_model = _primary_gemini_model(model)
            second = _gemini_transcript(audio, model, review=True, exclude_model=first_model, **options)
            return _compare_transcript(text, second)
        if provider != "groq":
            raise
        print("Döküm farklı. Aynı kayıt ikinci hizmetle kontrol ediliyor.", flush=True)
        try:
            second = _gemini_transcript(audio, model, review=True, **options)
        except RuntimeError:
            if getattr(transcript, "model", None) == "whisper-large-v3-turbo":
                # The same recording and recognizer would not be independent evidence.
                raise mismatch from None
            print("Gemini dökümü alınamadı. Aynı kayıt Groq Whisper Turbo ile kontrol ediliyor.", flush=True)
            try:
                second = _groq_transcript(audio, os.environ.get("GROQ_API_KEY", "").strip(),
                                          model="whisper-large-v3-turbo")
            except RuntimeError:
                print("Yedek döküm alınamadı. İlk kontrolün ret kararı geçerli.", flush=True)
                raise mismatch from None
        _compare_transcript(text, second)
        transcript = second
    if not presenter:
        return radio_wordmarks.approved(text, transcript, pcm)


def _join_conditional(words):
    """Join separate Turkish clitics (ise, ile, idi, imiş) to their exact harmonized form."""
    result = []
    for word in words:
        if word in ("ise", "ile", "idi", "imiş") and result and result[-1].isalpha():
            stem = result[-1]
            vowel = next((ch for ch in reversed(stem) if ch in _VOWELS), "")
            if vowel and (len(stem) >= 2 or (stem == "o" and word != "ile")):
                ends_vowel = stem[-1] in _VOWELS
                buf = "y" if ends_vowel else ""
                if word == "ise":
                    result[-1] = stem + buf + ("sa" if vowel in _BACK_VOWELS else "se")
                    continue
                if word == "ile":
                    result[-1] = stem + buf + ("la" if vowel in _BACK_VOWELS else "le")
                    continue
                if word == "idi":
                    stop = "t" if not ends_vowel and stem[-1] in _VOICELESS else "d"
                    result[-1] = stem + buf + stop + _FOUR_WAY[vowel]
                    continue
                if word == "imiş":
                    result[-1] = stem + buf + "m" + _FOUR_WAY[vowel] + "ş"
                    continue
        result.append(word)
    return result


def _stutter_roots(text):
    """Find root words that explicitly carry a stutter pattern in the expected script."""
    normalized = _normalize_text(text).replace("'", "")
    roots = set()
    for match in _STUTTER_ROOT.finditer(normalized):
        frag = match.group("frag")
        sep = match.group("sep")
        root = match.group("root")
        has_dash = any(ch in sep for ch in "-–—")
        has_repeat = frag in re.findall(r"[a-zçğıöşü]+", sep)
        if has_dash or has_repeat or frag not in _COMMON_SHORT_WORDS:
            roots.add(root)
    return roots


def _expanded_stutter_roots(expected_text, expected_words):
    roots = _stutter_roots(expected_text)
    if not roots:
        return roots
    expanded = set(roots)
    for idx, word in enumerate(expected_words):
        if word in roots and idx + 1 < len(expected_words):
            joined = _join_conditional([word, expected_words[idx + 1]])
            if len(joined) == 1:
                expanded.add(joined[0])
    return expanded


def _collapse_stutters(words, stutter_roots):
    if not stutter_roots:
        return words
    result = []
    for word in words:
        if word in stutter_roots:
            while result and 1 <= len(result[-1]) <= 3 and word.startswith(result[-1]):
                result.pop()
        result.append(word)
    return result


def _vocable_tolerant_match(exp, got):
    """Allow at most 1-2 closed-set dramatic vocable edits when core words match."""
    exp_core = [word for word in exp if word not in _VOCABLES]
    if not exp_core:
        return False
    got_core = [word for word in got if word not in _VOCABLES]
    if exp_core != got_core:
        return False
    diffs = 0
    for op, a, b, c, d in difflib.SequenceMatcher(None, exp, got, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if not (all(word in _VOCABLES for word in exp[a:b])
                and all(word in _VOCABLES for word in got[c:d])):
            return False
        diffs += max(b - a, d - c)
    return diffs <= 2


def _spoken_form(words):
    # Narrow, reviewable orthographic variants. Do not collapse arbitrary word boundaries.
    text = " ".join(words)
    text = re.sub(r"\b(?:bişey|bi şey|birşey)\b", "bir şey", text)
    text = re.sub(r"\bnapacaksın\b", "ne yapacaksın", text)
    # Some recognizers attach the first-person question particle. Require
    # vowel harmony and all five letters, including the question's m.
    def separate_question(match):
        stem, vowel = match.groups()
        last = next((c for c in reversed(stem) if c in _VOWELS), "")
        return f"{stem} m{vowel}y{vowel}m" if _FOUR_WAY.get(last) == vowel else match[0]
    text = re.sub(r"\b([a-zçğıöşü]{2,})m([iıuü])y\2m\b", separate_question, text)
    # Keep the person and number. Only match these whole kinship words,
    # never a free-form prefix or a near match to an unrelated word.
    text = re.sub(r"\bağabey(ler)?\b", r"abi\1", text)
    text = re.sub(r"\bağabey((?:im|in|imiz|iniz)(?:i|e|de|den|le|in)?)\b", r"ab\1", text)
    # STT can split uyuyakal- after uyuya. Preserve every letter and suffix.
    text = re.sub(r"\buyuya (?=kal[a-zçğıöşü]*\b)", "uyuya", text)
    for joined, separate in (("herşey", "her şey"), ("birçok", "bir çok"),
                             ("birkaç", "bir kaç"), ("hiçbir", "hiç bir")):
        text = re.sub(rf"\b{joined}\b", separate, text)
    return _join_conditional(text.split())


_HALF_HOUR = re.compile(r"(?<![\w.,:/+-])(0?[1-9]|1[012])[:.]30(?:'?(dan?))?(?!\w|[.,:/-]\d)")


def _read_half_hour(match):
    hour = _INTEGER.sub(_spoken_integer, str(int(match[1])))
    suffix = {None: "", "da": "ta", "dan": "tan"}[match[2]]
    return f"{hour} buçuk{suffix}"


def _compare_transcript(text, transcript):
    if not transcript.strip() or transcript.upper() == "[SES YOK]":
        raise QualityMismatch("Ses kontrolü kayıtta konuşma duymadı.")

    expected, heard = _words(text), _words(transcript)
    # ASR can render "dokuz buçukta" as "09.30'da". Do not change general
    # tokenization, timestamps, 24-hour values, dates or numeric identifiers.
    if any(w in ("buçuk", "buçukta", "buçuktan") for w in expected):
        heard = _words(_HALF_HOUR.sub(_read_half_hour, _normalize_text(transcript)))
    stutter_roots = _expanded_stutter_roots(text, expected)
    exp_norm = _collapse_stutters(_spoken_form(expected), stutter_roots)
    got_norm = _collapse_stutters(_spoken_form(heard), stutter_roots)
    if exp_norm != got_norm and not _vocable_tolerant_match(exp_norm, got_norm):
        opcodes = [item for item in difflib.SequenceMatcher(None, exp_norm, got_norm, autojunk=False).get_opcodes()
                   if item[0] != "equal"]
        chosen = next(
            (item for item in opcodes
             if not (all(word in _VOCABLES for word in exp_norm[item[1]:item[2]])
                     and all(word in _VOCABLES for word in got_norm[item[3]:item[4]]))),
            opcodes[0],
        )
        _, a, b, c, d = chosen
        want = " ".join(exp_norm[a:min(b, a + 5)]) or "∅"
        got = " ".join(got_norm[c:min(d, c + 5)]) or "∅"
        expected_word = exp_norm[a] if a < b else ""
        heard_word = got_norm[c] if c < d else ""
        raise QualityMismatch(
            f"Replik ile döküm uyuşmuyor. Beklenen «{want}», duyulan «{got}».",
            expected_word=expected_word,
            heard_word=heard_word,
            expected_span=want if 1 <= b - a <= 3 and len(want) <= 35 else "",
            # Contractions and stutters may shift token offsets across speakers.
            expected_index=a if a < b and expected == exp_norm else None,
        )
