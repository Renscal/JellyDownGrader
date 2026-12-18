# JellyDownGrader

Re-encodes a Jellyfin library to a browser-safe format on a separate Debian
box, then replaces the originals.

Each file becomes:

- **Video:** H.264 High 4.0, 8-bit 4:2:0, scaled to 720p. Plays directly in every browser.
- **Container:** MP4 with `faststart`.
- **Audio track 1:** the original track, stream-copied, marked default. Your existing audio stays the default.
- **Audio track 2:** a loudness-normalised AAC stereo track (EBU R128, −23 LUFS). Quieter dialogue is not boosted; only the overall level is evened out.
- **Subtitles:** WebVTT sidecar files, auto-generated with Whisper, in the original language and in Danish.

Jobs run in the background on the worker. The worker pauses while the machine is under load or while someone is watching on Jellyfin.

> **Status:** early development. See [Status](#status) for what exists now.

## Components

| Part | Where it runs | Language | Status |
|---|---|---|---|
| `worker/` | Debian box | Python 3.11+ | Core logic in place (see Status) |
| `plugin/` | Jellyfin server | C# (.NET) | Not started |

The worker reads and writes the Jellyfin library over a network share (NFS or SMB). It keeps local working copies in a scratch directory.

## Priority

Jobs are processed in this order:

1. **Movies**, newest-added first.
2. **Series**, one at a time, episodes in season and episode order (S01E01, S01E02, ..., then the next season).
   - If any series was added in the last 7 days, series are ordered newest-added first.
   - Otherwise series are ordered by play count over the last 7 days (Playback Reporting plugin), with newest-added as tiebreak.

A series is finished before the next one starts.

## Encoding profiles

| Content | Profile | CRF | Tune |
|---|---|---|---|
| Movies | `MOVIE_PROFILE` | 24 | film |
| Episodes | `EPISODE_PROFILE` | 25 | film |
| Animation | `ANIMATION_PROFILE` | 25 | animation |

All profiles use:

- Video: `libx264`, High profile, Level 4.0, `preset slower`, `aq-mode=3`, `maxrate 3M`, `bufsize 6M`.
- Scaling: `scale=-2:720` with Lanczos, `format=yuv420p`.
- Frame rate: kept as-is. Sources above 30 fps (50/60) are reduced to 30 fps.
- Container: MP4 with `+faststart`. Embedded subtitle streams are dropped.

Audio uses two tracks. Track 0 is the original, copied with no re-encoding. Track 1 is AAC-LC stereo, 128 kbps, loudness-normalised to −23 LUFS with a true-peak ceiling of −2 dBTP. Normalisation is two-pass: a first pass measures the track, and a second pass applies the correction linearly.

## Worker configuration

Copy `worker/jdg.example.toml` and pass it with `--config`. All keys are optional; any key you leave out uses the default below. Unknown keys or sections are rejected with an error, so typos don't silently do nothing.

> The loader already validates every key below. Each key takes effect when its feature lands; see [Status](#status). Until then, settings only matter for the parts that exist.

### `[paths]`

| Key | Default | Meaning |
|---|---|---|
| `library_share` | `/mnt/jellyfin-media` | Mount point of the Jellyfin library (NFS/SMB). |
| `scratch_dir` | `/var/tmp/jdg-scratch` | Local directory for working copies. Needs enough free space for one encoded file plus its source. |
| `state_db` | `/var/lib/jdg/state.db` | SQLite file holding the job queue and status. |
| `ffmpeg` | `"ffmpeg"` | ffmpeg binary to run. Set a full path to use a private build. |
| `ffprobe` | `"ffprobe"` | ffprobe binary to run. |

### `[encoding]`

| Key | Default | Meaning |
|---|---|---|
| `movie_crf` | `24` | Quality for movies. Lower means better quality and a larger file. |
| `episode_crf` | `25` | Quality for episodes. |
| `animation_crf` | `25` | Quality for animation (used with `-tune animation`). |
| `preset` | `"slower"` | x264 speed/size trade-off. Slower presets give smaller files at the same CRF, but take longer. |
| `max_fps` | `30` | Sources above this frame rate are reduced to it. |
| `maxrate` | `"3M"` | Peak bitrate cap. |
| `bufsize` | `"6M"` | Rate-control buffer, paired with `maxrate`. |

### `[loudness]`

| Key | Default | Meaning |
|---|---|---|
| `target_lufs` | `-23.0` | Integrated loudness target (EBU R128). |
| `true_peak` | `-2.0` | True-peak ceiling in dBTP. |
| `lra` | `11.0` | Loudness range target. |
| `audio_bitrate` | `"128k"` | Bitrate of the normalised AAC track. |

### `[subtitles]`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Turn subtitle generation on or off. |
| `whisper_model` | `"large-v3"` | faster-whisper model. Smaller models are faster but less accurate. |
| `device` | `"auto"` | `"auto"`, `"cuda"` or `"cpu"`. |
| `compute_type` | `"int8"` | Use `int8` on CPU, `float16` on CUDA. |
| `original_language` | `"auto"` | Spoken language. `"auto"` detects it; set an ISO code (e.g. `"en"`) to skip detection. |
| `translate_to` | `["da"]` | Extra languages, translated from the transcript (not Whisper's own translate, which only outputs English). |
| `translation_model` | `"facebook/nllb-200-distilled-600M"` | Machine-translation model for the extra languages. |

### `[stress]`

The worker pauses when any high threshold is crossed. It resumes only after every low threshold has held for `hold_seconds` in a row. The two levels stop it from flapping on and off around one limit.

| Key | Default | Meaning |
|---|---|---|
| `load_high` | `1.0` | Pause when the 5-minute load per core goes above this. |
| `load_low` | `0.7` | Load per core must stay below this to resume. |
| `temp_high_c` | `85.0` | Pause at or above this CPU temperature. |
| `temp_low_c` | `78.0` | Temperature must stay below this to resume. |
| `hold_seconds` | `60.0` | How long calm must last before resuming. |
| `sample_seconds` | `15.0` | How often the machine is checked. |
| `pause_on_playback` | `true` | Pause while Jellyfin has an active playback session. |

Pausing sends `SIGSTOP` to the encoder process, and resuming sends `SIGCONT`, so no progress is lost.

### `[jellyfin]`

| Key | Default | Meaning |
|---|---|---|
| `url` | `"http://jellyfin.local:8096"` | Jellyfin base URL. |
| `api_key` | `""` | API key from the Jellyfin dashboard (Administration → API Keys). Keep this out of version control. |
| `popularity_window_days` | `7` | Play-count window for the series fallback. |
| `recent_series_days` | `7` | A series added within this many days counts as recent. |

## Safety rules (planned: enforced once the verification step is built)

Originals are deleted only after the new file passes every check:

1. The output probes as 720p, and its duration is within 1% of the source.
2. A full decode (`ffmpeg -v error -i out -f null -`) reports no errors.
3. The output has two audio tracks, and track 1 (the original) is the default.
4. Subtitle `.vtt` files exist and parse.
5. The output is written to the share under a temporary name, then renamed into place atomically.

If any check fails, the job is marked `error`, the original is left untouched, and the failure is logged. Interrupted jobs are retried; the temporary files they leave behind are cleaned up on the next run.

**Originals are deleted immediately after verification.** There is no holding period.

## Install (worker, Debian)

```bash
sudo apt install ffmpeg python3          # needs libx264 (and the native aac encoder)
git clone https://github.com/Renscal/JellyDownGrader.git
cd JellyDownGrader
sudo install -d /etc/jdg /var/lib/jdg
sudo cp worker/jdg.example.toml /etc/jdg/jdg.toml
python3 -m unittest discover -s worker/tests -t worker
```

The worker needs no third-party Python packages for the core logic. Subtitle generation will need `faster-whisper` and a translation model once that part is added.

## Development

Run the unit tests from the repository root:

```bash
python3 -m unittest discover -s worker/tests -t worker -v
```

The tests cover queue ordering, encode command construction, loudness parsing, the stress gate and config loading. They do not run ffmpeg, so they pass without a working encoder.

## Status

| Area | Status |
|---|---|
| Queue ordering (movies first, series by recency / 7-day popularity) | Done, tested |
| Encode command builder (H.264 720p, two audio tracks, loudness) | Done, tested. Takes the ffmpeg binary as a parameter. End-to-end run on a generated clip passes. |
| Loudness two-pass measure and parse | Done, tested. Output track measures −23.0 LUFS on the test clip. |
| Stress gate (hysteresis, playback pause) | Done, tested |
| Config loader (TOML, defaults, unknown-key errors) | Done, tested |
| Verification (720p, H.264, two audio tracks with only the original default, duration, full decode) | Done, tested, including end-to-end. Subtitle VTT checks not yet added. |
| Worker job loop, state DB, scratch handling, deletion | Not started |
| Subtitles (faster-whisper, Danish translation) | Not started |
| Jellyfin plugin (C#, queue view, settings page) | Not started |

**Known blockers on the development machine:**

- The system `ffmpeg` package needs `libjxl` 0.13, but the system has 0.12, and `libjxl` is pinned in `/etc/pacman.conf` for Hyprland. Resolved: a private ffmpeg 9.1 is built into `~/.local/bin` (libx264 enabled, libjxl disabled). Point `paths.ffmpeg` and `paths.ffprobe` at it.
- `dotnet` is not installed, so the plugin can't be built yet.

**Running the end-to-end test with the private build:**

```bash
JDG_FFMPEG=$HOME/.local/bin/ffmpeg JDG_FFPROBE=$HOME/.local/bin/ffprobe \
  python3 -m unittest discover -s worker/tests -t worker
```

The end-to-end test is skipped when ffmpeg isn't found.

## Open questions

- **Browser playback of the original audio track.** The original track is kept as the default. If it is AC3, E-AC3 or DTS, browsers can't decode it, which breaks direct play. Options: re-encode the original to AAC stereo as the default, or accept a server-side transcode. This is decided once a real source is probed.
- **Item identity in Jellyfin.** The output is MP4, so the filename or container can change, which may reset watched state. Keeping the base filename should help. This needs checking on a real item.
- **Hardware for Danish translation.** The NLLB model needs enough CPU or GPU on the worker.

## Licence

Not yet chosen.
