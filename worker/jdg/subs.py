"""Subtitles: WebVTT output, Whisper transcription, and translation.

- Transcription uses faster-whisper in the original language. The language is
  detected unless `original_language` is set.
- Extra languages are translated from the transcript, not by Whisper's own
  translate task (that only outputs English). Translation is skipped for any
  language equal to the source language.
- Files are written as WebVTT sidecars named `<Movie>.<lang>.vtt`, which
  browsers play directly.

faster-whisper and transformers are imported only when used, so the rest of
the worker and its tests run without them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Sequence


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def format_timestamp(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    total_ms = round(seconds * 1000)
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def _clean(text: str) -> str:
    # "-->" inside cue text would be read as a timing line; collapse blank lines.
    lines = [line.strip() for line in text.splitlines()]
    lines = [line.replace("-->", "->") for line in lines if line]
    return "\n".join(lines)


def to_webvtt(cues: Sequence[Cue]) -> str:
    """WebVTT document. Empty cues are dropped; cues are kept in time order."""
    out = ["WEBVTT", ""]
    for cue in sorted(cues, key=lambda c: (c.start, c.end)):
        text = _clean(cue.text)
        if not text or cue.end <= cue.start:
            continue
        out.append(f"{format_timestamp(cue.start)} --> {format_timestamp(cue.end)}")
        out.append(text)
        out.append("")
    return "\n".join(out)


def needs_translation(source_lang: str, target_lang: str) -> bool:
    return source_lang.lower() != target_lang.lower()


def translate_cues(
    cues: Sequence[Cue],
    source_lang: str,
    target_lang: str,
    translator: Callable[[list[str], str, str], list[str]],
) -> list[Cue]:
    """Translate cue text, keeping the original timings. `translator` takes
    (texts, source_lang, target_lang) and returns one string per text."""
    if not needs_translation(source_lang, target_lang):
        return list(cues)
    texts = [c.text for c in cues]
    translated = translator(texts, source_lang, target_lang)
    if len(translated) != len(cues):
        raise ValueError("translator returned a different number of lines")
    return [Cue(c.start, c.end, t) for c, t in zip(cues, translated)]


def transcribe(
    audio_path: str,
    *,
    model_name: str,
    device: str = "auto",
    compute_type: str = "int8",
    language: str | None = None,
) -> tuple[str, list[Cue]]:
    """Transcribe with faster-whisper. Returns (language, cues)."""
    from faster_whisper import WhisperModel  # imported lazily

    model = WhisperModel(model_name, device=device, compute_type=compute_type)
    segments, info = model.transcribe(
        audio_path,
        language=None if not language or language == "auto" else language,
        vad_filter=True,
        beam_size=5,
    )
    cues = [Cue(s.start, s.end, s.text) for s in segments]
    return info.language, cues


def write_vtt(path: str, cues: Iterable[Cue]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(to_webvtt(list(cues)))


def nllb_translator(model_name: str) -> Callable[[list[str], str, str], list[str]]:
    """Build a translator backed by an NLLB model via transformers. Language
    codes are mapped to NLLB's codes for the languages this project uses."""
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # imported lazily

    codes = {"en": "eng_Latn", "da": "dan_Latn", "de": "deu_Latn", "sv": "swe_Latn",
             "no": "nob_Latn", "fr": "fra_Latn", "es": "spa_Latn"}
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name)

    def translate(texts: list[str], source: str, target: str) -> list[str]:
        if source not in codes or target not in codes:
            raise ValueError(f"no NLLB code for {source!r} -> {target!r}")
        tokenizer.src_lang = codes[source]
        out: list[str] = []
        for i in range(0, len(texts), 16):
            batch = tokenizer(texts[i:i + 16], return_tensors="pt", padding=True)
            generated = model.generate(
                **batch,
                forced_bos_token_id=tokenizer.convert_tokens_to_ids(codes[target]),
                max_new_tokens=256,
            )
            out.extend(tokenizer.batch_decode(generated, skip_special_tokens=True))
        return out

    return translate
