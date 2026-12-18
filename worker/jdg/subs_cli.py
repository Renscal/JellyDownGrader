"""Subtitle work that runs in its own process, so it can be paused like ffmpeg.

It needs faster-whisper (and transformers for translation), which live in a
separate Python environment. The worker runs it with that environment's
python, from the worker directory:

    python -m jdg.subs_cli transcribe AUDIO MODEL DEVICE COMPUTE LANGUAGE
    python -m jdg.subs_cli translate MODEL SRC TGT   (cues JSON on stdin)

Both print JSON on stdout.
"""

from __future__ import annotations

import json
import sys

from .subs import Cue, nllb_translator, transcribe, translate_cues


def _cues_to_json(cues: list[Cue]) -> list[dict]:
    return [{"start": c.start, "end": c.end, "text": c.text} for c in cues]


def _cues_from_json(items: list[dict]) -> list[Cue]:
    return [Cue(float(i["start"]), float(i["end"]), str(i["text"])) for i in items]


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: transcribe|translate ...", file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "transcribe" and len(rest) == 5:
        audio, model, device, compute, language = rest
        lang, cues = transcribe(audio, model_name=model, device=device,
                                compute_type=compute, language=language)
        json.dump({"language": lang, "cues": _cues_to_json(cues)}, sys.stdout)
        return 0
    if cmd == "translate" and len(rest) == 3:
        model, src, tgt = rest
        cues = _cues_from_json(json.load(sys.stdin))
        translated = translate_cues(cues, src, tgt, nllb_translator(model))
        json.dump({"cues": _cues_to_json(translated)}, sys.stdout)
        return 0
    print(f"bad arguments for {cmd!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
