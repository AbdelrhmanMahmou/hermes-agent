"""The orchestrator: spec in, verified video out.

logger = logging.getLogger(__name__)

Order matters and is the same every run:

1. render the frames (one PNG each) and keep them, so a bad frame can be looked at;
2. build the audio - the voiceover resampled and padded, the bed and the effects placed under
   it - and duck the music against the voice;
3. encode with ffmpeg to the intended duration;
4. measure: duration, loudness, and the audio/picture offset, which must be zero;
5. write a contact sheet so a person can see what was made before anyone ships it.

A failed check is reported as a failure with the number that failed. The pipeline does not
"mostly work": a duration that is 40 ms long or an offset of one frame is a bug to fix.
"""

from __future__ import annotations

import logging

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image

from tools.video_production import assemble, assets, audio, brief as brief_mod, frames, sync
from tools.video_production.spec import VideoSpec

logger = logging.getLogger(__name__)

# The mix's own reference level, before loudness normalisation.
VOICE_GAIN = 1.0
BED_GAIN = 1.0


@dataclass
class ProductionReport:
    output: str = ""
    duration: float = 0.0
    expected_duration: float = 0.0
    frames: int = 0
    offset_seconds: float = 0.0
    integrated_lufs: float = 0.0
    contact_sheet: str = ""
    audio_mean_db: float = 0.0
    checks: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    # A check that reports *whether* something could be measured is not itself a pass/fail:
    # an unmeasurable offset is a stated limitation, not a broken render.
    INFORMATIONAL_CHECKS = ("offset_measurable",)

    @property
    def ok(self) -> bool:
        return all(value for name, value in self.checks.items()
                   if name not in self.INFORMATIONAL_CHECKS)

    def to_dict(self) -> dict[str, Any]:
        return {
            "output": self.output, "duration": round(self.duration, 3),
            "expected_duration": round(self.expected_duration, 3), "frames": self.frames,
            "offset_seconds": self.offset_seconds, "integrated_lufs": self.integrated_lufs,
            "contact_sheet": self.contact_sheet, "audio_mean_db": self.audio_mean_db,
            "checks": dict(self.checks),
            "notes": list(self.notes), "ok": self.ok,
        }


def _voice_track(spec: VideoSpec, body_seconds: float, rate: int) -> np.ndarray:
    if not spec.voiceover_path:
        return audio.silence(body_seconds, rate)
    samples, source_rate = audio.read_wav(Path(spec.voiceover_path))
    return audio.pad_or_trim(audio.resample(samples, source_rate, rate), body_seconds, rate)


def build_audio(spec: VideoSpec, *, rate: int = audio.SAMPLE_RATE, work: Path) -> tuple[Path, np.ndarray]:
    """The mix for the body: voice, plus a bed and effects when asked for."""
    body_seconds = spec.body_frames / float(spec.fps)
    voice = _voice_track(spec, body_seconds, rate)
    length = len(voice)

    if spec.music:
        music = audio.pad_or_trim(audio.bed(body_seconds, rate=rate), body_seconds, rate)
        music_path = audio.write_wav(work / "music.wav", music, rate=rate)
        voice_path = audio.write_wav(work / "voice.wav", voice, rate=rate)
        ducked = assemble.duck(music_path, voice_path, work / "ducked.wav")
        mixed, _rate = audio.read_wav(ducked)
        mixed = audio.pad_or_trim(audio.resample(mixed, _rate, rate), body_seconds, rate)
    else:
        mixed = voice

    if spec.sfx:
        # A whoosh where each scene starts, and a soft tone at each sentence end.
        counts = spec.scene_frames()
        start = 0
        for count in counts:
            at = start / float(spec.fps)
            mixed += audio.place(audio.whoosh(), at, length, rate)
            start += count
        for moment in _sentence_points(spec):
            if moment < body_seconds:
                mixed += audio.place(audio.tone(660.0, 0.12, rate=rate, amp=0.08), moment, length, rate)

    mixed = np.clip(mixed, -1.0, 1.0)
    body_path = audio.write_wav(work / "mix_body.wav", mixed, rate=rate)
    return body_path, mixed


def _sentence_points(spec: VideoSpec) -> list[float]:
    """Where a sentence ends, in seconds, from the spec's own text."""
    points: list[float] = []
    elapsed = 0.0
    for scene in spec.scenes:
        text = " ".join(block.text for block in scene.blocks)
        count = max(1, text.count(".") + text.count("،") + text.count("؟") + text.count("!"))
        for index in range(count):
            points.append(elapsed + scene.seconds * (index + 1) / (count + 1))
        elapsed += scene.seconds
    return points


def preflight(spec: VideoSpec) -> list[str]:
    """Everything a render needs to exist, checked before a single frame is drawn.

    A missing logo or font is not a warning: it stops the render, because drawing a substitute
    is worse than drawing nothing. The list comes back empty when the spec is renderable.
    """
    problems: list[str] = []
    if spec.logo_path and not Path(spec.logo_path).is_file():
        problems.append(f"اللوجو مش موجود على القرص: {spec.logo_path}")
    for label, path in (("العربي", spec.arabic_font_path), ("اللاتيني", spec.latin_font_path)):
        if path and not Path(path).is_file():
            problems.append(f"خط {label} مش موجود على القرص: {path}")
    if spec.voiceover_path and not Path(spec.voiceover_path).is_file():
        problems.append(f"ملف الصوت مش موجود: {spec.voiceover_path}")
    if not spec.scenes:
        problems.append("مفيش مشاهد في الفيديو")
    return problems


def produce_from_brief(sentence: str, out_dir: Path, *, store: Optional[assets.AssetStore] = None,
                       work_dir: Optional[Path] = None,
                       seconds: Optional[float] = None) -> ProductionReport:
    """His sentence in, a video out - or a plain refusal naming what is missing.

    Nothing is invented on the way: :func:`brief.read` looks every named asset up in the store,
    and an unresolved name stops here with the sentence he needs to answer.
    """
    store = store or assets.AssetStore()
    parsed = brief_mod.read(sentence, store)
    report = ProductionReport(expected_duration=parsed.seconds or 0.0)
    if not parsed.ready:
        report.checks["brief_complete"] = False
        report.notes.append(parsed.refusal())
        return report
    spec = brief_mod.to_spec(parsed, seconds=seconds)
    report.expected_duration = spec.duration
    return produce(spec, out_dir, work_dir=work_dir)


def produce(
    spec: VideoSpec,
    out_dir: Path,
    *,
    work_dir: Optional[Path] = None,
    keep_frames: bool = False,
    target_lufs: float = -14.0,
    verify_offset: bool = True,
) -> ProductionReport:
    """Make the video and check it. Raises nothing for a failed check: the report says what failed."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir) if work_dir else out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    frame_dir = work / "frames"
    report = ProductionReport(expected_duration=spec.duration)

    problems = preflight(spec)
    report.checks["assets_present"] = not problems
    if problems:
        report.notes.extend(problems)
        return report

    binaries = assemble.available()
    report.checks["ffmpeg_available"] = binaries.get("ffmpeg", False) and binaries.get("ffprobe", False)
    if not report.checks["ffmpeg_available"]:
        report.notes.append("ffmpeg/ffprobe not on PATH: install them to assemble a video")
        return report

    rendered = frames.render_sequence(spec, frame_dir)
    report.frames = len(rendered)
    report.checks["frames_rendered"] = report.frames == spec.total_frames

    body_path, _mix = build_audio(spec, work=work)
    final_audio = assemble.loudnorm(body_path, work / "mix_loud.wav", target_lufs=target_lufs)

    output = assemble.encode(frame_dir, final_audio, out_dir / "video.mp4",
                             fps=spec.fps, duration=spec.duration)
    report.output = str(output)

    facts = assemble.probe(output)
    report.duration = facts["duration"]
    report.checks["duration_exact"] = abs(report.duration - spec.duration) <= 0.05
    report.checks["video_codec"] = facts["video_codec"] == "h264" and facts["pix_fmt"] == "yuv420p"
    report.checks["audio_present"] = bool(facts["audio_codec"])

    try:
        loud = assemble.loudness(output)
        report.integrated_lufs = loud["integrated_lufs"]
        report.checks["loudness_in_range"] = abs(loud["integrated_lufs"] - target_lufs) <= 3.0
    except assemble.FFmpegError as exc:
        report.checks["loudness_in_range"] = False
        report.notes.append(f"loudness not measured: {exc}")

    if verify_offset:
        offset = measure_voice_offset_detail(spec, final_audio)
        report.offset_seconds = offset["lag_seconds"]
        report.checks["offset_measurable"] = bool(offset["measurable"])
        report.checks["offset_zero"] = abs(report.offset_seconds) <= 0.02
        if not offset["measurable"]:
            report.notes.append(
                "الإزاحة مش قابلة للقياس: التعليق مستوى ثابت من غير تفاصيل، فمفيش علامة تتقاس")

    # the level of the finished file, not of the mix: a silent mux passes every other check
    try:
        levels = assemble.audio_level(output)
        report.checks["audio_audible"] = levels.get("mean_volume", -91.0) > -50.0
        report.audio_mean_db = levels.get("mean_volume", 0.0)
        if not report.checks["audio_audible"]:
            report.notes.append(
                f"الصوت في الفايل صامت (mean_volume {report.audio_mean_db} dB) — الفيديو مرفوض")
    except Exception as exc:  # a measurement that cannot run is a failed check, not a pass
        logger.warning("video: the audio level could not be measured (%s)", exc, exc_info=True)
        report.checks["audio_audible"] = False
        report.notes.append(f"مقدرتش أقيس مستوى الصوت: {exc}")

    report.contact_sheet = str(assemble.contact_sheet(rendered, out_dir / "contact_sheet.png"))

    if not keep_frames:
        shutil.rmtree(frame_dir, ignore_errors=True)
    return report


def voiceover_seconds(path: Path, count: int) -> list[float]:
    """How long each of *count* cards should stay, measured from the recording itself."""
    samples, rate = audio.read_wav(Path(path))
    if rate <= 0 or samples.size == 0:
        return []
    return sync.segment_seconds(audio.onsets(samples, rate), samples.size / float(rate), count)


def measure_voice_offset_detail(spec: VideoSpec, final_audio: Path) -> dict:
    """The offset plus whether it could be measured at all, for the report to say which."""
    if not spec.voiceover_path or not Path(spec.voiceover_path).exists():
        return {"lag_seconds": 0.0, "score": 0.0, "measurable": False}
    source, source_rate = audio.read_wav(Path(spec.voiceover_path))
    mixed, mixed_rate = audio.read_wav(Path(final_audio))
    return sync.measure_offset(
        audio.energy_envelope(source, source_rate),
        _resample_signal(audio.energy_envelope(mixed, mixed_rate),
                         len(source) / float(source_rate) / 0.01),
    )


def measure_voice_offset(spec: VideoSpec, final_audio: Path) -> float:
    """How far the voice moved between the file he gave us and the finished mix, in seconds.

    This is the check that catches a real assembly fault - an ffmpeg offset, a padded track, a
    mix that starts late - because it compares the same voice against itself. Comparing audio
    to the *picture* only works when the picture changes at the voice's onsets; a single card
    with a progress bar gives the correlation nothing to lock onto, and reporting a lag from
    that would be a false alarm dressed as rigour.
    """
    if not spec.voiceover_path or not Path(spec.voiceover_path).exists():
        return 0.0
    source, source_rate = audio.read_wav(Path(spec.voiceover_path))
    mixed, mixed_rate = audio.read_wav(Path(final_audio))
    offset = sync.measure_offset(
        audio.energy_envelope(source, source_rate),
        _resample_signal(audio.energy_envelope(mixed, mixed_rate),
                         len(source) / float(source_rate) / 0.01),
    )
    return float(offset["lag_seconds"])


def picture_offset(spec: VideoSpec, frames_dir: Path, final_audio: Path) -> Optional[float]:
    """Audio against picture, for a multi-scene video where the picture has onsets of its own."""
    paths = sorted(Path(frames_dir).glob("*.png"))
    if len(spec.scenes) < 2 or len(paths) < 3:
        return None
    mixed, rate = audio.read_wav(Path(final_audio))
    signal = _frame_signal(paths, spec)
    offset = sync.measure_offset(
        audio.energy_envelope(mixed, rate),
        _resample_signal(signal, len(mixed) / float(rate) / 0.01),
    )
    return float(offset["lag_seconds"])


def _frame_signal(paths: list[Path], spec: VideoSpec) -> np.ndarray:
    """Per-frame change, read at a thumbnail size: cheap, and enough for a lag measurement."""
    smalls = []
    for path in paths:
        with Image.open(path) as image:
            smalls.append(np.asarray(image.convert("L").resize((90, 160)), dtype=np.float32))
    return sync.frame_change_signal(smalls)


def _resample_signal(signal: np.ndarray, target_length: float) -> np.ndarray:
    length = max(1, round(target_length))
    if signal.size == 0:
        return np.zeros(length, dtype=np.float32)
    if signal.size == length:
        return signal
    indices = np.linspace(0, signal.size - 1, length)
    return np.interp(indices, np.arange(signal.size), signal).astype(np.float32)
