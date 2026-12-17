"""One opted-in serial. A published artifact is the only way to advance the cursor."""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pilot
import pilot_qa
from pilot_gemini import _prepare_performances, _check_direction_variety, check_narrator
from pilot_writer import QuotaPause
from radio_cast import ProjectState, cast_file
from radio_episode import DURATIONS, source_sections, source_limit

QUEUE = "radyo-gunluk.json"
STATE = Path("pilot-state")
OUTPUT = Path("output")
JOB = Path(".daily-job.json")
RETAKE = "Son bölümü yeniden kaydet"
PREVIEW = "Ara kaydı dinle"


def emit(text):
    print(text, flush=True)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        for key, value in values.items():
            f.write(f"{key}={value}\n")


def validate(queue):
    if (not isinstance(queue, dict) or queue.get("version") != 1
            or queue.get("status") not in ("active", "paused", "done", "closed")
            or queue.get("minutes") not in DURATIONS or type(queue.get("split")) is not bool
            or type(queue.get("checkpoint")) is not bool
            or type(queue.get("episode")) is not int or type(queue.get("count")) is not int
            or not 1 <= queue["episode"] <= queue["count"]
            or not re.fullmatch(r"[0-9]{1,24}", str(queue.get("session", "")))
            or not re.fullmatch(r"[0-9a-f]{64}", str(queue.get("plan", "")))):
        raise ValueError("Günlük seri kaydı geçersiz. Üretim başlatılmadı.")


def check_plan(story, minutes, split):
    book = pilot.story_path(story).read_text(encoding="utf-8-sig")
    sections = source_sections(book, minutes, auto_split=split)
    if any(len(item) > source_limit(minutes) for item in sections):
        raise ValueError("Seride fazla uzun bölüm var. Önce bölüm planını kontrol edin.")
    return len(sections), pilot.identity(story, minutes, split, sections)


def prepared_episode(queue, *, manual=False):
    """Match a checked-in adaptation to this exact daily plan, never by title alone."""
    path = pilot.ROOT / Path(queue["story"]).with_suffix(".radio.json").name
    locked = queue.get("adaptation")
    if not path.is_file():
        if locked:
            raise ValueError("Kayıtlı uyarlama eksik. Başka bir senaryo üretilmedi.")
        return None
    book = json.loads(path.read_text(encoding="utf-8-sig"))
    single = book.get("pilot_episode")
    if single is not None and (not manual or single != queue["episode"]):
        if locked:
            raise ValueError("Kayıtlı seri uyarlaması değişti.")
        return None
    fingerprint = pilot.identity(book)
    if locked and locked != fingerprint:
        raise ValueError("Kayıtlı uyarlama değişti. Bölüm ilerletilmedi.")
    if any(book[k] != queue[k] for k in ("story", "minutes", "split", "narrator")) or queue["series"]:
        if locked:
            raise ValueError("Uyarlama ayarları değişti.")
        return None
    if book["plan"] != queue["plan"] or len(book["episodes"]) != (1 if single else queue["count"]):
        raise ValueError("Hazır senaryonun kaynak metni veya bölüm planı farklı.")
    if not locked and (queue["checkpoint"] or queue.get("last_completed")):
        return None  # Don't switch an existing Groq production to a newly added script.
    episode = book["episodes"][0 if single else queue["episode"] - 1]
    actors = {line["character"] for scene in episode["scenes"] for line in scene["lines"]}
    roles = {k: v for k, v in book["cast"].items() if v["name"] in actors}
    script = _prepare_performances({"title": episode["title"], "cast": roles, "scenes": episode["scenes"]})
    check_narrator(script, queue["narrator"])
    _check_direction_variety(script)
    pilot.valid_script(script, queue["minutes"])
    script["adaptation"] = fingerprint
    return script


def match_pilot(story, minutes, split, episode, narrator, series, ending, state):
    """Allow a manual pilot and the series to use the same approved adaptation."""
    if (series or ending != "Otomatik" or not (pilot.ROOT / Path(story).with_suffix(".radio.json").name).is_file()):
        return None
    # A resumed manual Groq production must never silently switch scripts.
    saved = list(state.glob("*.json"))
    if saved and not any(json.loads(p.read_text(encoding="utf-8")).get("adaptation") for p in saved):
        return None
    if saved:
        split, narrator = pilot.saved_options(state)
    count, plan = check_plan(story, minutes, split)
    if not 1 <= episode <= count:
        raise ValueError("Bölüm numarasını kontrol edin.")
    return prepared_episode(dict(story=story, minutes=minutes, split=split, episode=episode,
                                 narrator=narrator, series=series, plan=plan, count=count, checkpoint=False), manual=True)


def update(store, queue, version):
    if not store.commit(queue, version):
        raise RuntimeError("Günlük seri eşzamanlı değişti. Yeni kayıt korunuyor.")


def retake_job(queue):
    # Only the job sees the retake's cursor. The series stays paused at its
    # original position and the first release keeps its own artifact and cache.
    return {**queue, **queue["retake"], "isolated": True}


def prepare_retake(store, queue, version, run_id, today):
    episode = queue.get("last_completed")
    if queue["status"] != "paused" or not episode or not queue.get("adaptation"):
        raise ValueError("Önce hazır senaryolu seriyi duraklatın. Son tamamlanan bölüm kullanılacak.")
    if check_plan(queue["story"], queue["minutes"], queue["split"]) != (queue["count"], queue["plan"]):
        raise ValueError("Kaynak metin değişti. Tekrar kaydı başlatılmadı.")
    previous = queue.get("retake", {})
    if previous.get("episode") != episode or previous.get("result") == "tamamlandı":
        if previous.get("run_id") == run_id:
            emit("Bu kayıt zaten tamamlandı.")
            return
        previous = dict(session=run_id, episode=episode, checkpoint=False)
    queue["retake"] = dict(previous, run_id=run_id, last_day=today, result="çalışıyor")
    job = retake_job(queue)
    validate(job)
    if not prepared_episode(job):
        raise ValueError("Özgün senaryo bulunamadı.")
    update(store, queue, version)
    emit(f"Yalnızca {episode}. bölüm yeniden kaydediliyor. Günlük seri duraklatıldı.")
    return job


def prepare(store, action, options, today, run_id):
    queue, version = store.load()
    if action == "Başlat":
        if queue and queue["status"] in ("active", "paused"):
            raise ValueError("Kayıtlı bir seri var. Önce onu sürdürün veya kapatın.")
        if queue and queue["session"] == run_id:
            raise ValueError("Bu başlatma isteği daha önce işlendi.")
        from sync_stories import resolve_choice
        story = resolve_choice(options["STORY"], "gunluk.yml", pilot.ROOT)
        minutes = int(options["MINUTES"])
        split = options["SPLIT"] == "true"
        count, plan = check_plan(story, minutes, split)
        narrator = options.get("NARRATOR", "").strip()
        if len(narrator) > 75 or (narrator and not narrator.isprintable()):
            raise ValueError("Geçersiz anlatıcı adı.")
        series = options.get("SERIES", "").strip()
        cast_file(series or Path(story).with_suffix("").as_posix())
        queue = dict(version=1, status="active", session=run_id, story=story, minutes=minutes,
                     split=split, episode=int(options["EPISODE"]), count=count, plan=plan,
                     narrator=narrator, series=series, checkpoint=False, last_day=None)
        validate(queue)
    elif not queue:
        emit("Kayıtlı günlük seri yok. Ses isteği gönderilmedi.")
        return
    elif action == PREVIEW:
        job = queue
        if queue["status"] == "paused" and queue.get("retake", {}).get("checkpoint"):
            job = retake_job(queue)
        if job["status"] not in ("active", "paused") or not job["checkpoint"]:
            raise ValueError("Dinlenebilecek bir ara kayıt bulunamadı.")
        validate(job)
        return {**job, "preview": True}
    elif action == "Durumu göster":
        emit(f"Seri durumu **{queue['status']}** · Bölüm {queue['episode']}/{queue['count']} · "
             f"Son sonuç {queue.get('result', 'bekleniyor')}.")
        if queue.get("retake"):
            emit(f"Tekrar kaydı · Bölüm {queue['retake']['episode']} · {queue['retake']['result']}")
        return
    elif action == RETAKE or (action == "schedule" and queue["status"] == "paused"
                              and queue.get("retake", {}).get("result") == "kota bekleniyor"
                              and queue["retake"]["run_id"] != run_id):
        if action == "schedule" and queue.get("retake", {}).get("last_day") == today:
            emit("Bugünkü deneme yapıldı. Sıradaki deneme yarın.")
            return
        return prepare_retake(store, queue, version, run_id, today)
    elif action in ("Duraklat", "Kapat"):
        if queue["status"] in ("active", "paused"):
            queue["status"] = "paused" if action == "Duraklat" else "closed"
            if queue.get("retake", {}).get("result") == "kota bekleniyor":
                queue["retake"]["result"] = "duraklatıldı"
            update(store, queue, version)
        emit("Günlük üretim devre dışı.")
        return
    elif action == "Sürdür":
        if queue["status"] != "paused" and not (
                queue["status"] == "active" and queue.get("result") == "kota bekleniyor"):
            raise ValueError("Yalnızca duraklatılmış veya kota bekleyen seri sürdürülebilir.")
        queue["status"] = "active"
        if queue.get("retake", {}).get("result") == "kota bekleniyor":
            queue["retake"]["result"] = "duraklatıldı"
    elif action != "schedule":
        raise ValueError("Geçersiz günlük işlem.")

    if queue["status"] != "active":
        emit("Etkin seri yok. Ses isteği gönderilmedi.")
        return
    # Only a deliberate resume may retry an interrupted job today. Never open
    # the next episode early or re-submit a request rejected for quota.
    retry_failed = action == "Sürdür" and queue.get("result") == "kontrol gerekli"
    if queue.get("last_day") == today and not retry_failed:
        if action == "Sürdür":
            update(store, queue, version)
        emit("Bugünkü deneme yapıldı. Sıradaki deneme yarın.")
        return
    if check_plan(queue["story"], queue["minutes"], queue["split"]) != (queue["count"], queue["plan"]):
        queue.update(status="paused", result="metin değişti")
        update(store, queue, version)
        raise ValueError("Kaynak veya bölüm sınırları değişti. Karışmayı önlemek için seri duraklatıldı.")
    prepared = prepared_episode(queue)
    if prepared is not None:
        queue["adaptation"] = prepared["adaptation"]
    queue.update(last_day=today, run_id=run_id, result="çalışıyor")
    update(store, queue, version)
    emit(f"**Bölüm {queue['episode']}/{queue['count']}** · Hedef {queue['minutes']} dakika.")
    return queue


def preview(queue):
    """Read only the contiguous, verified takes. No calls to the writer, TTS or STT."""
    validate(queue)
    if not queue.get("preview") or not queue["checkpoint"] or not any(STATE.glob("*.json")):
        raise ValueError("Önizleme için kayıtlı senaryo gerekli.")
    return pilot.run(queue["story"], queue["minutes"], True, STATE, OUTPUT, preview=True,
                     episode=queue["episode"], auto_split=queue["split"], narrator=queue["narrator"],
                     series=queue["series"], prepared=prepared_episode(queue) if queue.get("adaptation") else None)


def produce(queue):
    validate(queue)
    if queue.get("preview"):
        raise ValueError("Önizlemede yeni ses üretilemez.")
    restored = any(STATE.glob("*.json"))
    if queue["checkpoint"] and not restored:
        raise RuntimeError("Önceki ara kayıt bulunamadı. Yeniden ücretli ses üretimi başlatılmadı.")
    prepared = prepared_episode(queue) if queue.get("adaptation") else None
    if prepared:
        emit("Hazır senaryo kullanılıyor. Seslendirme ve kelime denetimi Gemini ile yapılacak.")
    token = pilot_qa.gemini_only.set(prepared is not None)
    try:
        pilot.run(queue["story"], queue["minutes"], True, STATE, OUTPUT, resume=restored,
                  episode=queue["episode"], auto_split=queue["split"], narrator=queue["narrator"],
                  series=queue["series"], prepared=prepared, isolated=bool(queue.get("isolated")))
    except QuotaPause:
        emit("Kota bekleniyor. Sonraki günlük denemede aynı bölüme devam edilecek.")
        return "quota"
    finally:
        pilot_qa.gemini_only.reset(token)
    for file in ("pilot.mp3", "senaryo.json"):
        path = OUTPUT / file
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"{file} eksik. Sıradaki bölüme geçilmedi.")
    return "ready"


def finish(store, job, result, uploaded, checkpoint):
    queue, version = store.load()
    if job.get("isolated"):
        if not queue.get("retake") or job != retake_job(queue) or queue["status"] != "paused":
            raise RuntimeError("Tekrar kaydı değişti. Seri ilerletilmedi.")
        take = queue["retake"]
        if result == "ready" and uploaded:
            take.update(checkpoint=False, result="tamamlandı", artifact_run=job["run_id"])
            emit("Yeni kayıt hazır. Günlük seri duraklatılmış durumda.")
        else:
            take["checkpoint"] = take["checkpoint"] or checkpoint
            take["result"] = "kota bekleniyor" if result == "quota" else "kontrol gerekli"
            emit(f"Tekrar kaydı · {take['result']}. Günlük seri duraklatılmış durumda.")
        update(store, queue, version)
        return
    if job != queue:
        raise RuntimeError("Seri durumu değişmiş. Bölüm ilerletilmedi.")
    if result == "ready" and uploaded:
        queue.update(checkpoint=False, result="tamamlandı", last_completed=job["episode"],
                     artifact_run=job["run_id"])
        if job["episode"] == job["count"]:
            queue["status"] = "done"
            emit("Final yüklendi. Seri tamamlandı.")
        else:
            queue["episode"] += 1
            emit(f"Kayıt yüklendi. Sırada {queue['episode']}. bölüm var.")
    else:
        queue["checkpoint"] = queue["checkpoint"] or checkpoint
        if result == "quota":
            queue["result"] = "kota bekleniyor"
        else:
            queue.update(status="paused", result="kontrol gerekli")
            emit("İş tamamlanamadı. Seri aynı bölümde duraklatıldı.")
    update(store, queue, version)


def main(stage):
    env = os.environ
    if stage == "preview":
        preview(json.loads(JOB.read_text(encoding="utf-8")))
        return
    if stage == "produce":
        output(result=produce(json.loads(JOB.read_text(encoding="utf-8"))))
        return
    store = ProjectState(pilot.ROOT, QUEUE, validate, "Günlük radyo serisini güncelle ")
    if not store.branch:
        raise RuntimeError("Günlük seri GitHub ana dalında çalışır.")
    if stage == "prepare":
        today = datetime.now(timezone(timedelta(hours=3))).date().isoformat()
        queue = prepare(store, env["ACTION"], env, today, env["GITHUB_RUN_ID"])
        if queue:
            JOB.write_text(json.dumps(queue, ensure_ascii=False), encoding="utf-8")
            scope = "retake" if queue.get("isolated") else "daily"
            output(run="preview" if queue.get("preview") else "yes", episode=queue["episode"],
                   prefix=f"radyo-{scope}-v1-{queue['session']}-{queue['episode']}-")
    elif stage == "finish":
        saved = env.get("SAVED") == "success"
        checkpoint = any(STATE.glob("*.json"))
        result = env.get("RESULT")
        uploaded = env.get("UPLOADED") == "success" and bool(env.get("ARTIFACT_ID"))
        if checkpoint and not saved and not uploaded:
            result = "error"
        finish(store, json.loads(JOB.read_text(encoding="utf-8")), result, uploaded, checkpoint)
        if result == "error":
            raise RuntimeError("Ara kayıt doğrulanamadı. Seriyi kontrol edin.")
    else:
        raise ValueError("Geçersiz işlem adımı.")


if __name__ == "__main__":
    main(sys.argv[1])
