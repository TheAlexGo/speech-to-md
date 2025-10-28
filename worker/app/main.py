from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from faster_whisper import WhisperModel

# =============================================================================
# Константы и пути
# =============================================================================

APP_TITLE = "Lecture MD Builder API"

DATA_DIR = Path("/data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

# WHISPER / ASR настройки
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "medium")       # base/small/medium/large-v3
WHISPER_COMPUTE = os.getenv("WHISPER_COMPUTE", "int8")     # int8 для CPU
WHISPER_RTF_EST = float(os.getenv("WHISPER_RTF_EST", "1.2"))  # warmup ETA: real-time factor

# LLM (DeepSeek) оценки
DEEPSEEK_TOKENS_PER_SEC = float(os.getenv("DEEPSEEK_TOKENS_PER_SEC", "40"))

# Вклад этапов в общий прогресс (в процентах)
PROGRESS_PREP_START = 5         # старт препроцесса
PROGRESS_PREP_END = 10          # окончание препроцесса
PROGRESS_ASR_START = 10         # старт ASR
PROGRESS_ASR_END = 70           # окончание ASR
PROGRESS_LLM_START = 75         # старт LLM
PROGRESS_LLM_NEAR_END = 95      # «почти готово» на LLM
PROGRESS_DONE = 100             # готово


# =============================================================================
# Утилиты времени / ETA
# =============================================================================

def ffprobe_duration_seconds(path: str) -> float:
    """Определить длительность аудио/видео файла в секундах (float)."""
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            text=True,
        ).strip()
        return float(out)
    except Exception:
        return 0.0


def parse_out_time_ms(line: str) -> float:
    """Парсит строку вида 'out_time_ms=1234567' → секунды (float)."""
    try:
        return max(0.0, float(line.strip().split("=", 1)[1]) / 1_000_000.0)
    except Exception:
        return 0.0


def fmt_eta(seconds: int) -> str:
    """Форматирует секунды в компактный человекочитаемый вид."""
    if seconds < 0:
        return "—"
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}ч {m:02d}м {s:02d}с"
    if m:
        return f"{m}м {s:02d}с"
    return f"{s}с"

def eta_from_elapsed(elapsed: float, progress: float) -> int:
    if progress <= 1e-6 or elapsed < 0.5:
        return -1
    rate = progress / max(elapsed, 1e-9)
    remain = (1.0 - progress) / max(rate, 1e-9)
    return int(remain)

class Eta:
    """Онлайн-оценка оставшегося времени по прогрессу 0..1."""
    def __init__(self, total: float):
        self.total = max(1e-6, total)
        self.start = time.time()
        self.last_progress = 0.0

    def update(self, progress: float) -> int:
        progress = min(max(progress, 0.0), 1.0)
        self.last_progress = progress
        elapsed = time.time() - self.start
        if progress <= 1e-6 or elapsed < 0.5:
            return -1
        rate = progress / elapsed  # progress per second
        remain = (1.0 - progress) / max(rate, 1e-9)
        return int(remain)


# =============================================================================
# Модель состояния задач и очередь событий для SSE
# =============================================================================

class JobState:
    """
    Хранит состояние задачи и канал событий (Queue) для Server-Sent Events.
    Статусы: queued|uploading|asr|llm|fallback|done|error
    """
    def __init__(self, job_id: str):
        self.id: str = job_id
        self.status: str = "queued"
        self.progress: int = 0
        self.user_prompt: str = ""
        self.error: Optional[Dict[str, Any]] = None
        self.result: Dict[str, Any] = {}
        self.events: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()

    def emit(self, event: str, data: Optional[Dict[str, Any]] = None) -> None:
        payload: Dict[str, Any] = {
            "event": event,
            "status": self.status,
            "progress": self.progress,
        }
        if data:
            payload.update(data)
        self.events.put(payload)


JOBS: Dict[str, JobState] = {}


def to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}


# =============================================================================
# Этап 0: препроцесс (ffmpeg) с прогрессом
# =============================================================================

def preprocess_audio_with_progress(job: JobState, src_path: Path) -> tuple[Path, float]:
    """
    Использует оригинальный файл без препроцесса. Ставит прогресс и возвращает
    путь к исходному аудио и его длительность (сек).
    """
    job.status = "asr"
    job.progress = PROGRESS_PREP_START
    job.emit("asr-prep", {"file": str(src_path)})

    total_sec_src = ffprobe_duration_seconds(str(src_path)) or 1.0
    job.progress = PROGRESS_PREP_END
    job.emit("asr-prep-progress", {
        "processed_sec": total_sec_src,
        "total_sec": total_sec_src,
        "eta_seconds": 0,
        "eta_human": fmt_eta(0),
    })

    job.progress = max(job.progress, PROGRESS_PREP_END)
    job.emit("asr-prep-done", {
        "progress": job.progress,
        "total_sec": total_sec_src,
    })
    return src_path, total_sec_src


# =============================================================================
# Этап 1: ASR с warmup ETA и фактическим прогрессом
# =============================================================================

def transcribe_with_progress(job: JobState, norm_wav: Path, total_sec: float) -> Path:
    """
    Транскрибация faster-whisper со streaming-итератором сегментов.
    Даёт warmup ETA до первых сегментов и фактический прогресс по таймкоду.
    Возвращает путь к asr_json.
    """
    # warmup ETA до первых сегментов
    warmup_running = True
    saw_first_segment = {"seen": False}
    eta_total_est = int(total_sec * WHISPER_RTF_EST)

    def warmup_ticker() -> None:
        start = time.time()
        while warmup_running and not saw_first_segment["seen"]:
            elapsed = time.time() - start
            remain = max(eta_total_est - int(elapsed), 0)
            job.progress = max(job.progress, PROGRESS_ASR_START)
            job.emit("asr-warmup", {
                "duration_sec": total_sec,
                "eta_seconds": remain,
                "eta_human": fmt_eta(remain),
            })
            time.sleep(1)

    threading.Thread(target=warmup_ticker, daemon=True).start()

    # запуск ASR
    job.status = "asr"
    job.progress = max(job.progress, PROGRESS_ASR_START)
    job.emit("asr-start", {"duration_sec": total_sec})

    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type=WHISPER_COMPUTE)
    segments_iter, info = model.transcribe(
        str(norm_wav),
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        word_timestamps=False,
    )

    asr_segments: list[Dict[str, Any]] = []
    last_end = 0.0
    eta_asr = Eta(total_sec)

    for seg in segments_iter:  # streaming
        saw_first_segment["seen"] = True
        asr_segments.append({
            "start": round(seg.start, 3),
            "end": round(seg.end, 3),
            "text": seg.text.strip(),
        })
        last_end = seg.end or last_end

        # прогресс как (последний таймкод / длительность)
        p = min(last_end / total_sec, 1.0)
        span = PROGRESS_ASR_END - PROGRESS_ASR_START
        job.progress = max(job.progress, PROGRESS_ASR_START + int(p * span))

        # ETA: сначала «тёплая», потом по факту
        eta_s = eta_asr.update(p)
        if eta_s < 0:
            elapsed = time.time() - eta_asr.start
            remain = max(eta_total_est - int(elapsed), 0)
            eta_h = fmt_eta(remain)
            eta_val = remain
        else:
            eta_h = fmt_eta(eta_s)
            eta_val = eta_s

        job.emit("asr-progress", {
            "processed_sec": last_end,
            "eta_seconds": eta_val,
            "eta_human": eta_h,
        })

    # завершение ASR
    nonlocal_warmup = locals()
    nonlocal_warmup  # silence linters
    warmup_running = False  # type: ignore[assignment]

    asr_json = DATA_DIR / f"{job.id}_asr.json"
    asr_json.write_text(json.dumps({
        "language": info.language,
        "segments": asr_segments,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    job.progress = max(job.progress, PROGRESS_ASR_END)
    job.emit("asr-done", {"asr_json": str(asr_json)})
    return asr_json


# =============================================================================
# Этап 2: Постобработка Markdown (DeepSeek) с ETA и fallback
# =============================================================================

def postprocess_markdown(
        job: JobState,
        asr_json: Path,
        audio_name: str,
        user_prompt: str,
) -> Dict[str, Any]:
    """
    Постобработка через DeepSeek (to_markdown.py) с приблизительным ETA.
    При ошибке — детерминированный fallback (to_markdown_fallback.py).
    Возвращает dict с путями / ошибками для включения в result.
    """
    out: Dict[str, Any] = {}
    md_path = DATA_DIR / f"{job.id}_lecture.md"

    # оценка входа/выхода и ETA
    raw_json = asr_json.read_text(encoding="utf-8")
    input_tokens_est = max(1, len(raw_json) // 4)
    output_tokens_est = max(256, int(input_tokens_est * 0.15))
    eta_total = int((input_tokens_est + output_tokens_est) / max(DEEPSEEK_TOKENS_PER_SEC, 1.0))

    job.status = "llm"
    job.progress = PROGRESS_LLM_START
    job.emit("llm-start", {
        "input_tokens_est": input_tokens_est,
        "output_tokens_est": output_tokens_est,
        "eta_seconds": eta_total,
        "eta_human": fmt_eta(eta_total),
        "user_prompt": user_prompt,
    })

    ticking = True
    env = {**os.environ, "USER_PROMPT": user_prompt}

    def ticker() -> None:
        start = time.time()
        while ticking:
            elapsed = time.time() - start
            p = min(elapsed / max(eta_total, 1), 0.95)
            span = PROGRESS_LLM_NEAR_END - PROGRESS_LLM_START
            job.progress = max(job.progress, PROGRESS_LLM_START + int(p * span))
            remain = max(eta_total - int(elapsed), 0)
            job.emit("llm-progress", {
                "eta_seconds": remain,
                "eta_human": fmt_eta(remain),
            })
            time.sleep(1)

    t = threading.Thread(target=ticker, daemon=True)
    t.start()

    # основной DeepSeek-проход
    cmd = ["python", "/srv/to_markdown.py", str(asr_json), audio_name]
    if user_prompt:
        cmd.append(user_prompt)
    subprocess.run(
        cmd,
        check=True, capture_output=True, text=True, env=env,
    )
    src_md = Path("/srv/lecture.md")
    if src_md.exists():
        shutil.copy2(src_md, md_path)
    out["markdown_path"] = str(md_path)
    job.emit("llm-done", {"markdown": str(md_path), "user_prompt": user_prompt})

    out["user_prompt"] = user_prompt
    return out


# =============================================================================
# Оркестратор задачи
# =============================================================================

def run_job(
        job: JobState,
        src_path: Path,
        audio_name: str,
        make_markdown: bool,
        user_prompt: str,
) -> None:
    try:
        # 0) Препроцесс
        norm_wav, total_sec_src = preprocess_audio_with_progress(job, src_path)

        # 1) ASR
        # Используем длительность нормализованного файла (может отличаться от исходной)
        total_sec = ffprobe_duration_seconds(str(norm_wav)) or total_sec_src or 1.0
        asr_json = transcribe_with_progress(job, norm_wav, total_sec)

        result: Dict[str, Any] = {
            "asr_json_path": str(asr_json),
            "audio_path": str(src_path),
        }
        result["user_prompt"] = user_prompt

        # 2) LLM
        if make_markdown:
            result.update(postprocess_markdown(job, asr_json, audio_name, user_prompt))

        # 3) Done
        job.status = "done"
        job.progress = PROGRESS_DONE
        job.result = result
        job.emit("done", result)

    except subprocess.CalledProcessError as e:
        job.status = "error"
        job.error = {"stderr": e.stderr}
        job.emit("error", {"stderr": e.stderr})
    except Exception as e:
        job.status = "error"
        job.error = {"error": str(e)}
        job.emit("error", {"error": str(e)})
    finally:
        # завершающий маркер для SSE-стрима
        job.events.put(None)


# =============================================================================
# FastAPI app и эндпоинты
# =============================================================================

app = FastAPI(title=APP_TITLE)


@app.post("/jobs")
async def create_job(
        file: UploadFile = File(...),
        audio_name: str = Form(default="audio.mp3"),
        make_markdown: bool | str = Form(default=True),
        user_prompt: str | None = Form(default=None),
):
    job_id = uuid.uuid4().hex
    job = JobState(job_id)
    JOBS[job_id] = job
    job.user_prompt = (user_prompt or "").strip()
    effective_audio_name = (audio_name or file.filename or "audio").strip() or "audio"

    # upload
    job.status = "uploading"
    job.progress = 1
    job.emit("upload-start", {"filename": file.filename})
    dst = DATA_DIR / f"{job_id}_{file.filename}"
    with dst.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    job.emit("upload-done", {"path": str(dst)})

    # background worker
    threading.Thread(
        target=run_job,
        args=(job, dst, effective_audio_name, to_bool(make_markdown), job.user_prompt),
        daemon=True,
    ).start()

    return JSONResponse({"ok": True, "job_id": job_id, "user_prompt": job.user_prompt})


@app.get("/jobs/{job_id}/status")
def job_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
    payload: Dict[str, Any] = {
        "ok": True,
        "job_id": job.id,
        "status": job.status,
        "progress": job.progress,
        "user_prompt": job.user_prompt,
    }
    if job.error:
        payload["error"] = job.error
    if job.result:
        payload["result"] = job.result
    return JSONResponse(payload)


@app.get("/jobs/{job_id}/events")
def job_events(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)

    def gen():
        # отправим текущее состояние сразу
        priming = {
            "event": "priming",
            "status": job.status,
            "progress": job.progress,
            "user_prompt": job.user_prompt,
        }
        yield f"data: {json.dumps(priming, ensure_ascii=False)}\n\n"
        while True:
            item = job.events.get()
            if item is None:
                yield "event: end\ndata: {}\n\n"
                break
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/jobs/{job_id}/result")
def job_result(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
    if job.status != "done":
        return JSONResponse({"ok": False, "error": "not_ready", "status": job.status}, status_code=409)
    return JSONResponse({"ok": True, "result": job.result})


@app.get("/health")
def health():
    return {"status": "ok"}
