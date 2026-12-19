"""Keep a book's named voices and acting baselines across independent runners."""
import base64
import copy
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from pilot_gemini import CAST_SLOTS, VOICES, compose_direction, extract_local_direction
from radio_profiles import actor_index, name_key, plain
import radio_habits


# Cast a new character once, then keep the named voice across episodes.
# Keep the original 6-voice prefix order intact for deterministic casting,
# and expand with the rest of the official Gemini prebuilt voices (excluding
# narrator voice Schedar) so large ensembles never run out of voices.
VOICE_POOLS = {
    "male": (
        "Orus", "Charon", "Fenrir", "Iapetus", "Puck", "Sadaltager",
        "Alnilam", "Algenib", "Algieba", "Enceladus", "Umbriel",
        "Rasalgethi", "Achird", "Zubenelgenubi", "Sadachbia",
    ),
    "female": (
        "Kore", "Leda", "Zephyr", "Aoede", "Gacrux", "Sulafat",
        "Vindemiatrix", "Despina", "Erinome", "Callirrhoe",
        "Autonoe", "Laomedeia", "Achernar", "Pulcherrima",
    ),
}

ARCHETYPE_POOLS = {
    "male_authority_baritone": ("Orus", "Alnilam", "Charon", "Algieba", "Iapetus", "Rasalgethi"),
    "male_crisp_adult": ("Charon", "Iapetus", "Rasalgethi", "Sadaltager", "Umbriel", "Orus"),
    "male_young_agile": ("Puck", "Sadachbia", "Achird", "Fenrir", "Zubenelgenubi", "Umbriel"),
    "male_rough_older": ("Algenib", "Enceladus", "Fenrir", "Algieba", "Zubenelgenubi", "Sadaltager"),
    "female_warm_mature": ("Sulafat", "Gacrux", "Vindemiatrix", "Despina", "Kore", "Callirrhoe"),
    "female_crisp_young": ("Leda", "Zephyr", "Erinome", "Aoede", "Laomedeia", "Autonoe",
                           "Kore", "Achernar", "Pulcherrima"),
}

_SLOT_DEFAULTS = {**VOICES, "C": "Orus", "D": "Leda", "E": "Fenrir", "F": "Zephyr"}
_LEGACY_FALLBACK = tuple(dict.fromkeys((
    "Kore", "Charon", "Leda", "Orus", "Zephyr", "Fenrir", "Schedar",
    "Puck", "Aoede", "Gacrux", "Sulafat", "Sadaltager", "Iapetus",
    *VOICE_POOLS["male"], *VOICE_POOLS["female"],
)))


class RecordingConflict(ValueError):
    """A recorded episode already has a different historical cast."""


def cast_file(series):
    # The id can be a nested story path, or a shared id for separately uploaded episodes.
    parts = [name_key(part) for part in series.split("/")]
    if any(not part or part in (".", "..") or "\\" in part for part in parts) or parts[0] == ".github":
        raise ValueError("Geçerli bir kitap veya seri adı kullanın.")
    # Book filenames can include apostrophes, punctuation and parentheses.
    if any(not re.fullmatch(r"[\w-][\w .-]{0,99}", part) or part.endswith(".") for part in parts):
        digest = hashlib.sha256("/".join(parts).encode()).hexdigest()
        return f"kadrolar/~{digest}.json"
    return "kadrolar/" + "/".join(parts) + ".json"


def cast_hint(roster):
    if not roster:
        return ""
    names = [{k: actor[k] for k in ("name", "aliases", "delivery", "profile", "archetype", "vocal_persona", "speech") if k in actor}
             for actor in roster["actors"]]
    return ("\nBu seride daha önce konuşan kişiler aşağıda. Kaynakta aynı kişi geri döndüğünde "
            "kadroda ve repliklerde kayıtlı adını aynen kullan. Yalnız bu bölümde konuşanları seç. "
            "Yeni bir kişi için ayrı bir ad kullan. Kayıtlı adlar: " + json.dumps(names, ensure_ascii=False))


class ProjectState:
    """Versioned GitHub Contents JSON, with a locked local equivalent for offline tests."""
    def __init__(self, root, filename, validate, message):
        self.file = filename
        self.validate = validate
        self.message = message
        self.local = root / self.file
        self.token = os.environ.get("PILOT_CAST_TOKEN")
        self.branch = os.environ.get("PILOT_CAST_BRANCH")
        self.repo = os.environ.get("GITHUB_REPOSITORY")
        if (self.branch or self.token) and not (self.branch and self.token and self.repo):
            raise ValueError("GitHub kaydı için depo yazma yetkisi gerekli.")

    def _request(self, method, payload=None):
        url = f"https://api.github.com/repos/{self.repo}/contents/{quote(self.file)}"
        if method == "GET":
            url += "?ref=" + quote(self.branch, safe="")
        req = Request(url, method=method, data=json.dumps(payload).encode() if payload else None,
                      headers={"Accept": "application/vnd.github+json", "Content-Type": "application/json"})
        req.add_unredirected_header("Authorization", "Bearer " + self.token)
        with urlopen(req, timeout=30) as response:
            return json.load(response)

    def load(self):
        if self.branch:
            try:
                item = self._request("GET")
            except HTTPError as error:
                with error:
                    if error.code == 404:
                        return None, None
                    raise RuntimeError(f"GitHub {self.file} dosyasını okuyamadı (HTTP {error.code}).") from None
            roster, version = json.loads(base64.b64decode(item["content"])), item["sha"]
        else:
            if not self.local.is_file():
                return None, None
            version = self.local.read_bytes()
            roster = json.loads(version)
        self.validate(roster)
        return roster, version

    def commit(self, roster, version):
        self.validate(roster)
        data = (json.dumps(roster, ensure_ascii=False, indent=2) + "\n").encode()
        if self.branch:
            payload = {"message": self.message + self.file, "branch": self.branch,
                       "content": base64.b64encode(data).decode("ascii")}
            if version:
                payload["sha"] = version
            try:
                self._request("PUT", payload)
            except HTTPError as error:
                with error:
                    if error.code in (409, 422):
                        return False
                    raise RuntimeError(f"{self.file} GitHub'a kaydedilemedi (HTTP {error.code}).") from None
        else:
            self.local.parent.mkdir(parents=True, exist_ok=True)
            # The operating system releases this lock even if a local run is interrupted.
            with self.local.with_suffix(".lock").open("a+b") as lock:
                lock.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                if (self.local.read_bytes() if self.local.exists() else None) != version:
                    return False
                with NamedTemporaryFile(dir=self.local.parent, delete=False) as tmp:
                    tmp.write(data)
                Path(tmp.name).replace(self.local)
        return True


class CastStore(ProjectState):
    def __init__(self, root, series):
        super().__init__(root, cast_file(series), validate_roster, "Seri oyuncu kadrosunu kaydet: ")


def validate_roster(roster):
    try:
        if not isinstance(roster["model"], str) or not roster["model"].strip():
            raise ValueError
        voices = [roster["narrator"]]
        names = {name_key("Anlatıcı")}
        if not isinstance(roster["actors"], list):
            raise ValueError
        actor_index(roster["actors"])
        for actor in roster["actors"]:
            if not isinstance(actor.get("profile", ""), str) or len(actor.get("profile", "")) > 240:
                raise ValueError
            if "archetype" in actor:
                if not isinstance(actor["archetype"], str) or actor["archetype"] not in ARCHETYPE_POOLS:
                    raise ValueError
            if "vocal_persona" in actor:
                if not isinstance(actor["vocal_persona"], str) or len(actor["vocal_persona"].strip()) > 95:
                    raise ValueError
            if "speech" in actor and radio_habits.clean(actor["speech"]) != actor["speech"]:
                raise ValueError
            key = name_key(actor["name"])
            if not key or key in names or not isinstance(actor["delivery"], str) or not 1 <= len(actor["delivery"].strip()) <= 65:
                raise ValueError
            names.add(key)
            voices.append(actor["voice"])
        if any(not isinstance(voice, str) or not voice.strip() for voice in voices) or len(set(voices)) != len(voices):
            raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError("Serinin kayıtlı oyuncu kadrosu geçersiz.") from None


def bind_cast(script, roster, default_model, *, recorded=False):
    # A..F are episode-local slots. Only the named character owns the series voice.
    previous = script.get("recording") if recorded else None
    if recorded and not previous:
        raise ValueError("Eski senaryonun kayıt ayarları eksik.")
    defaults = previous["voices"] if previous else _SLOT_DEFAULTS
    if roster is None:
        roster = {"model": previous["model"] if previous else default_model,
                  "narrator": defaults["N"], "actors": []}
    else:
        roster = copy.deepcopy(roster)
    if not recorded and script.get("theme"):
        roster.setdefault("theme", script["theme"])
    by_name = actor_index(roster["actors"])
    learn = not recorded and script.get("speech_style") == radio_habits.STYLE
    if learn:
        # Reconcile again if another runner committed a cast between writing and recording.
        script = dict(script, cast=copy.deepcopy(script["cast"]))
        radio_habits.prepare(script["cast"], roster, script["scenes"])
    used = {roster["narrator"], *(actor["voice"] for actor in roster["actors"])}
    voices = {"N": roster["narrator"]}
    replacements = {}
    names_in_episode = set()
    # Give known roles first choice. Old scripts without voice_type keep their slot preferences.
    ordered = sorted(script["cast"].items(), key=lambda item: (
        item[1].get("voice_type", "unknown") == "unknown", item[0]))
    for slot, role in ordered:
        if slot not in CAST_SLOTS:
            raise ValueError("Geçersiz oyuncu yuvası.")
        actor = by_name.get(plain(role["name"]))
        key = plain(actor["name"] if actor else role["name"])
        if key in names_in_episode:
            raise ValueError("Aynı karakter bölümde iki oyuncuya atanmış.")
        names_in_episode.add(key)
        kind = role.get("voice_type", "unknown")
        if kind != "unknown" and kind not in VOICE_POOLS:
            raise ValueError("Geçersiz oyuncu ses türü.")
        archetype = role.get("archetype")
        if archetype is not None:
            if not isinstance(archetype, str) or archetype not in ARCHETYPE_POOLS:
                raise ValueError("Geçersiz oyuncu ses arketipi.")
            if kind in VOICE_POOLS and not archetype.startswith(kind + "_"):
                raise ValueError("Oyuncu ses arketipi ses türüyle uyumlu olmalı.")
        if actor and not recorded and kind in VOICE_POOLS and any(
                actor["voice"] in pool for label, pool in VOICE_POOLS.items() if label != kind):
            raise ValueError(f"{actor['name']} için seçilen ses türü kayıtlı kadroyla çelişiyor. Kadroyu kontrol edin.")
        if actor is None:
            if not recorded and role.get("voice_type") == "unknown":
                raise ValueError(f"{role['name']} için ses türü belirsiz. Kadroya uygun sesi ekleyin.")
            if recorded:
                pool = (defaults[slot],)
            elif kind in VOICE_POOLS:
                if archetype and archetype.startswith(kind + "_"):
                    pool = tuple(dict.fromkeys((*ARCHETYPE_POOLS[archetype], *VOICE_POOLS[kind])))
                else:
                    pool = VOICE_POOLS[kind]
            else:
                first = (defaults[slot],) if slot in defaults else ()
                pool = tuple(dict.fromkeys((*first, *_LEGACY_FALLBACK)))
            voice = next((v for v in pool if v not in used), None)
            if not voice:
                raise ValueError("Seride yeni karakter için atanabilecek ayrı bir ses kalmadı.")
            actor = {"name": role["name"].strip(), "voice": voice, "delivery": role["delivery"].strip()}
            for field in ("profile", "aliases", "archetype", "vocal_persona"):
                value = role.get(field)
                if isinstance(value, str):
                    value = value.strip()
                if value:
                    actor[field] = value
            roster["actors"].append(actor)
            used.add(voice)
        if learn and role.get("speech"):
            actor["speech"] = role["speech"]
        voices[slot] = actor["voice"]
        replacements[slot] = actor
        if recorded and (defaults[slot] != actor["voice"] or role["delivery"].strip() != actor["delivery"]):
            raise RecordingConflict("Eski bölümün oyuncu kaydı seri kadrosuyla çelişiyor.")
    if recorded and (previous["model"] != roster["model"] or defaults["N"] != voices["N"]):
        raise RecordingConflict("Eski bölümün ses modeli veya anlatıcısı seri kadrosuyla çelişiyor.")
    validate_roster(roster)
    if recorded:
        return script, roster
    if "B" not in voices:
        voices["B"] = next(v for v in (defaults["B"], defaults["A"], "Leda", "Orus", *_LEGACY_FALLBACK)
                           if v not in voices.values())
    result = {**script, "cast": {s: {k: a[k] for k in ("name", "delivery", "profile", "aliases",
                                                        "archetype", "vocal_persona", "speech") if k in a}
                                 for s, a in replacements.items()},
              "scenes": copy.deepcopy(script["scenes"]), "recording": {"model": roster["model"], "voices": voices}}
    for scene in result["scenes"]:
        for line in scene["lines"]:
            slot = line["speaker"]
            if slot == "N":
                continue
            local = extract_local_direction(line["direction"], script["cast"][slot])
            actor = replacements[slot]
            line["character"] = actor["name"]
            line["direction"] = compose_direction(actor["delivery"], local, actor.get("vocal_persona", ""))
    return result, roster


def persist_cast(store, script, model, snapshot, *, recorded):
    for _ in range(3):
        roster, version = snapshot
        try:
            result, updated = bind_cast(script, roster, model, recorded=recorded)
        except RecordingConflict:
            if "series_cast" in script:
                raise
            print("Bu eski bölüm kendi kayıtlı oyuncularıyla sürdürülüyor. Sonraki bölümler seri kadrosunu kullanacak.",
                  flush=True)
            return script
        if updated == roster or store.commit(updated, version):
            return {**result, "series_cast": store.file}
        snapshot = store.load()
    raise RuntimeError("Seri kadrosu kaydedilemedi. Depo yazma yetkisini kontrol edip yeniden deneyin.")
