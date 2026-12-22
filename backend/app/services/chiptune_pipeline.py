"""
Chiptune generation pipeline: Spotify track → chiptune_data, transcribed by
MakeTabs from the recording, part by part.

  1. yt-dlp           download the audio
  2. Demucs           separate it into stems (vocals, drums, bass, guitar, piano, other)
  3. beat grid        BPM readout + display grid (playback uses exact times)
  4. stem_transcriber follow each part with the method that suits it:
                      sung melody and bass line pitch-tracked (pYIN) and cut
                      into legato notes at real attacks; chords from the
                      guitar/keys stems per strum; drum hits from the drum stem
  5. chiptune_builder one chip voice per part, exact times in seconds, plus a
                      self-check against the full recording

Nothing is added that the recording does not contain.

chiptune_data:
{
  "bpm": 120.0,
  "source": "transcribed",
  "accuracy": {"supported": 0.9, "coverage": 0.7, "notes": 1234, "drum_hits": 800, ...},
  "tracks": {
    "melody":  {"waveform": "square",   "sections": [...]},
    "harmony": {"waveform": "sawtooth", "sections": [...]},
    "bass":    {"waveform": "triangle", "sections": [...]},
    "drums":   {"waveform": "noise",    "patterns": [{"measure", "beat", "type", "t", "vel"}]}
  }
}
Note: {"pitch": 64, "beat": 0-15, "dur": slots, "t": seconds, "len": seconds, "vel": 0-1}
The player uses t/len/vel; beat/dur/measure are the display grid.
"""

import asyncio
import logging
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.models.chiptune import ChiptuneGeneration

logger = logging.getLogger(__name__)

_pipeline_lock = threading.Lock()

# 3.5.0: rhythm guitar keeps sounding: faint strums of the chord fill gaps, split strums rejoin, re-struck pitches separate.
# 3.4.0: an off-centre sung note takes the neighbouring semitone the band and the singer agree on.
# 3.3.0: notes start at the attack heard in their stem; bass overtones out of harmony.
# 3.2.0: sung melody from RMVPE instead of pYIN.
# 3.1.0: own transcription, part by part from Demucs stems (no Songsterr).
# 3.0.0 was the full-mix-only version. Never use 2.x — stale DB rows carry them.
CURRENT_ALGORITHM = "3.5.0"


def _download_audio(work_dir: str, title: str, artist: str) -> str:
    import yt_dlp

    query = f"ytsearch1:{artist} - {title} official audio"
    output_template = str(Path(work_dir) / "audio.%(ext)s")
    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": output_template,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extractor_args": {"youtube": {"skip": ["dash", "hls"]}},
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([query])

    wav = Path(work_dir) / "audio.wav"
    if not wav.exists():
        raise FileNotFoundError("yt-dlp did not produce audio.wav")
    return str(wav)


def build_from_audio(
    audio_path: str,
    duration_ms: int,
    on_step=lambda step: None,
    work_dir: str | None = None,
    stems: dict[str, str] | None = None,
) -> dict:
    """Recording → chiptune_data. Separate from the download so the bench and
    the listening renders run exactly the production path (`stems` lets them
    reuse a separation they already have)."""
    from app.services.beat_grid import build_beat_grid
    from app.services.chiptune_builder import build_chiptune_data, mix_reference
    from app.services.stem_transcriber import separate, transcribe_stems

    if stems is None:
        on_step("separating")
        stems = separate(audio_path, work_dir or tempfile.mkdtemp(prefix="maketabs_stems_"))

    on_step("analyzing")
    grid = build_beat_grid(audio_path, duration_ms)

    on_step("transcribing")
    parts = transcribe_stems(audio_path, stems)

    on_step("building")
    return build_chiptune_data(parts, grid, mix_reference(audio_path, parts.tuning))


def _run_chiptune_sync(title: str, artist: str, duration_ms: int, on_step) -> dict:
    with _pipeline_lock:
        work_dir = tempfile.mkdtemp(prefix="maketabs_chiptune_")
        try:
            logger.info("Chiptune pipeline start: %s — %s", artist, title)
            on_step("downloading")
            audio = _download_audio(work_dir, title, artist)
            return build_from_audio(audio, duration_ms, on_step, work_dir)
        except Exception:
            logger.exception("Chiptune pipeline failed for %s — %s", artist, title)
            raise
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)


# ── Public coroutine ──────────────────────────────────────────────────────────

async def process_chiptune_job(
    job_id: str,
    title: str,
    artist: str,
    duration_ms: int,
) -> None:
    engine = create_async_engine(settings.database_url, echo=False)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async def _get_job(session) -> ChiptuneGeneration | None:
        r = await session.execute(
            select(ChiptuneGeneration).where(ChiptuneGeneration.id == job_id)
        )
        return r.scalar_one_or_none()

    async with Session() as session:
        job = await _get_job(session)
        if job is None:
            await engine.dispose()
            return
        job.status = "processing"
        await session.commit()

    loop = asyncio.get_running_loop()

    async def _update_step(step: str) -> None:
        async with Session() as s:
            j = await _get_job(s)
            if j:
                j.current_step = step
                await s.commit()

    def on_step(step: str) -> None:
        future = asyncio.run_coroutine_threadsafe(_update_step(step), loop)
        try:
            future.result(timeout=10)
        except Exception:
            pass

    try:
        chiptune_data = await asyncio.to_thread(
            _run_chiptune_sync, title, artist, duration_ms, on_step
        )

        async with Session() as session:
            job = await _get_job(session)
            if job is None:
                return
            job.status = "done"
            job.completed_at = datetime.now(timezone.utc)
            job.chiptune_data = chiptune_data
            await session.commit()

    except Exception as exc:
        async with Session() as session:
            job = await _get_job(session)
            if job:
                job.status = "failed"
                job.error_message = str(exc)[:500]
                await session.commit()
    finally:
        await engine.dispose()
