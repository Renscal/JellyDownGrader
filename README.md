# JellyDownGrader

Re-encodes a Jellyfin library to a browser-safe format on a separate Debian
box, then replaces the originals.

Each file becomes:

- **Video:** H.264 High 4.0, 8-bit 4:2:0, scaled to 720p. Plays directly in every browser.
- **Container:** MP4 with `faststart`.
- **Audio:** one AAC-LC stereo track, marked default. It is the original audio converted to AAC, so it plays in every browser. AC3, E-AC3 and DTS originals are converted too.
- **Subtitles:** WebVTT sidecar files, auto-generated with Whisper, in the original language and in Danish.

Jobs run in the background on the worker. The worker pauses while the machine is under load or while someone is watching on Jellyfin.

**Pre-processing rule:** the work a browser would otherwise need from the server is done ahead of time. Every stream in a processed file is browser-playable (H.264 video, AAC audio, WebVTT subtitles), so a processed item plays directly with no server-side transcode. Items the plugin hasn't finished yet still play from their original file, which may need a server transcode until processing catches up.

> **Status:** early development. See [Status](#status) for what exists now.

## Components

| Part | Where it runs | Language | Status |
|---|---|---|---|
| `worker/` | Debian box | Python 3.11+ | Core logic in place (see Status) |
| `plugin/` | Jellyfin server | C# (.NET 10, Jellyfin 12.x) | Built, unit-tested. Not yet loaded in a live Jellyfin (see Status). |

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

Audio is one track: the original, converted to AAC-LC stereo at 192 kbps and marked default. There is no second track and no loudness processing.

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
| `audio_bitrate` | `"192k"` | AAC-LC bitrate of the converted audio track. |
| `audio_channels` | `2` | Output channel count. `2` is a stereo downmix. |

### `[subtitles]`

Subtitles run in their own Python environment, because faster-whisper is installed there and not in the worker's. Set `python` to that environment's interpreter. Transcription and translation run as subprocesses, so they pause with the encoder.

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Turn subtitle generation on or off. |
| `python` | `"python3"` | Interpreter with `faster-whisper` installed (and `transformers` for translation). |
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

## Running the worker

Under systemd this is `systemctl start jdg`. To run it by hand, from the `worker/` directory:

```bash
cd worker && python3 -m jdg --config /etc/jdg/jdg.toml
```

The worker refuses to start unless `[worker] api_token` is set. It keeps its queue in `paths.state_db`. On start it requeues any job that was running when it stopped.

It runs one job at a time. Each job goes through: encode to scratch, verify, copy to a staging name next to the original, check the copy, swap, then the refresh policy. A failed job is marked `error` with its message; the original is left as it was. Use `POST /retry-errors` to requeue failed jobs.

### Plugin API

The plugin talks to the worker over HTTP on `[worker] api_host:api_port`. Every request must send the header `X-Jdg-Token: <api_token>`.

| Method and path | Body | Purpose |
|---|---|---|
| `POST /jobs` | list of `{item_id, kind, path, series_id?, season?, episode?, season_complete?}` | Add jobs in the order given. `kind` is `movie` or `episode`. Items already queued or done are ignored. |
| `GET /status` | none | Queue counts and pause state (`user`, `stress`). |
| `GET /stats` | none | Storage saved by processed files that still exist on the share. If the share is unmounted or empty, returns `available: false` rather than zero. |
| `POST /pause` | none | User pause. Also flushes any waiting library refresh. |
| `POST /resume` | none | Clears the user pause. |
| `POST /retry-errors` | none | Requeues every failed job. |

Bad input returns `400`, a wrong or missing token returns `401`.

### Pausing

The worker pauses when the stress gate says so, or when the user pauses from Jellyfin. A running encode is stopped with `SIGSTOP` and continued with `SIGCONT`, so it keeps its progress. A job that exceeds its timeout is killed.

## Subtitles

For each job, subtitles are made from the original audio before anything is swapped in:

1. **Transcribe** in the spoken language. The language is detected unless `original_language` is set.
2. **Refuse an empty track.** If no speech is found, the job fails and the original is kept.
3. **Translate** each language in `translate_to` that differs from the source. Translation runs from the transcript, not through Whisper's own translate task, which only outputs English. A language equal to the source is skipped.
4. **Write WebVTT** sidecars, `<Name>.<lang>.vtt`, next to the processed file. They are swapped in together with the video.

Accuracy depends on the Whisper model. On the test clip (Danish speech, generated with espeak-ng), `tiny` mistranscribes Danish badly, while `small` with the language fixed transcribes it correctly. Use `large-v3` (the default) for the best quality, if the worker has a GPU; on CPU it's much slower than real time.

## Original lifecycle

The original file stays in place, unchanged and playable, for the whole job.

1. **Read:** the worker reads the original from the library share. It never writes to it during processing.
2. **Stage:** the processed file is written to scratch, then copied to a hidden staging name next to the original (`.jdg-new-<name>.mp4`).
3. **Verify:** the staged file passes every check (see Safety rules). A file that fails is discarded and the original is kept.
4. **Swap:** only then is the staged file moved into place.
   - Same name (`movie.mp4` → `movie.mp4`): one atomic overwrite. The path is never empty.
   - Different name (`movie.mkv` → `movie.mp4`): the new file is moved in first, then the original is removed. For a moment both exist, and the library refresh shows the item once it's done.
5. **Recover:** a staging file left by an interrupted run is removed when the worker starts. Originals are never touched by recovery.

The swap refuses to run if the target path already holds a different file, so nothing is overwritten by accident.

## Jellyfin plugin

The plugin is in `plugin/JellyDownGrader`. It adds two admin pages in the Jellyfin dashboard:

- **Settings:** an **Enabled** switch (see below), worker URL, API token (must equal the worker's `api_token`), play-count window, recent-series window, whether to use Playback Reporting, and **Storage saved**.
- **Storage saved:** the space saved by processed files that still exist, with the totals before and after processing. The figure comes from the worker's `GET /stats`. Deleting a processed item from the server removes its saving from the total, because the worker only counts files that are still on the share.
- **JellyDownGrader queue:** worker status, **Queue library** (builds the ordered queue and sends it to the worker), **Pause** and **Resume** (your pause, which also runs any waiting library refresh), and **Retry failed**.

### Installing the plugin

The repository publishes a plugin manifest and a release zip:

1. In Jellyfin, open **Dashboard → Plugins → Repositories → New Repository**.
2. Name: `JellyDownGrader`. URL: `https://raw.githubusercontent.com/Renscal/JellyDownGrader/main/manifest.json`.
3. Open the **Catalogue** tab, install **JellyDownGrader**, and restart Jellyfin.
4. In the plugin's settings, enter the worker URL and the API token printed by `deploy/install.sh`.

The manifest points at the `v0.1.2` release zip, built for Jellyfin 10.11 (the plugin targets .NET 9 and Jellyfin.Controller 10.11.11). A plugin built for a different Jellyfin major version does not load, so match the release to your server. Its MD5 checksum is in `manifest.json`. Each new release needs a new zip, a new version entry in `manifest.json`, and a matching checksum.

**Enabled switch:** when off, the plugin refuses queue, pause, resume and retry actions (HTTP 409) and the queue page shows that it is disabled. Turning it off also pauses the worker, and turning it on resumes it. Both take effect at once, with no Jellyfin or worker restart. Storage saved stays visible while disabled, since it's read-only. Jobs already running finish or wait as the worker's pause rules say.

The plugin builds the queue from the library using the ordering rules in the README's Priority section. Items that already look pre-made (MP4, H.264, 720p, one AAC track) are skipped.

Admin endpoints (all need Jellyfin's admin policy):

| Method and path | Purpose |
|---|---|
| `POST /Jdg/Queue` | Build the queue from the library and send it to the worker. |
| `GET /Jdg/Status` | Worker status. |
| `GET /Jdg/Stats` | Storage saved (from the worker). |
| `POST /Jdg/Pause` | User pause. |
| `POST /Jdg/Resume` | Resume after a user pause. |
| `POST /Jdg/RetryErrors` | Requeue failed jobs. |

### Building

```bash
export DOTNET_ROOT=$HOME/.dotnet PATH=$HOME/.dotnet:$PATH   # if dotnet is user-installed
cd plugin
dotnet test JellyDownGrader.Tests        # ordering rules
dotnet build JellyDownGrader             # output: JellyDownGrader/bin/Debug/net10.0/
```

Install by copying the built `JellyDownGrader.dll` into a folder under Jellyfin's `plugins/` directory (for example `plugins/JellyDownGrader/`), then restarting Jellyfin. Jellyfin's packaging step (a `meta.json` and zip) is not written yet.

### Play counts (Playback Reporting)

The series fallback reads play counts from the Playback Reporting plugin's query endpoint (`/user_usage_stats/submit_custom_query`), over the window in `PopularityWindowDays`. The SQL assumes a table named `PlaybackActivity` with `ItemId` and `DateCreated` columns. Check this against the installed plugin version. If the query fails, ordering falls back to recency only, and the failure is not reported.

## Storage accounting

For each processed item the worker records the original's size, the processed file's size plus its subtitle files, and the final path. `GET /stats` totals `original − output` over items whose processed file still exists. Deleting the media on the server deletes that file, so the item leaves the total automatically.

If the library share is unmounted or empty, every file would look deleted, so the worker reports `available: false` instead of a misleading zero. Use a non-empty share for this check; a library that is legitimately empty will also show as unavailable.

## Library refresh timing

Jellyfin is told to refresh its library only at these points:

- **Movies:** after each movie is swapped in.
- **Episodes:** when a whole season is finished, or when you pause the pipeline from the Jellyfin plugin. A stress pause does not trigger a refresh.

A refresh picks up every processed file, so each refresh clears the waiting list. Until a refresh runs, finished episodes may still show their original file, and staged swaps may show as two copies.

## Safety rules (planned: enforced once the verification step is built)

Originals are deleted only after the new file passes every check:

1. The output probes as 720p, and its duration is within 1% of the source.
2. A full decode (`ffmpeg -v error -i out -f null -`) reports no errors.
3. The output has exactly one audio track, it is AAC, and it is the default.
4. Subtitle `.vtt` files exist and parse.
5. The output is written to the share under a temporary name, then renamed into place atomically.

If any check fails, the job is marked `error`, the original is left untouched, and the failure is logged. Interrupted jobs are retried; the temporary files they leave behind are cleaned up on the next run.

**Originals are deleted immediately after verification.** There is no holding period.

## Install on Debian

Run from a checkout of the repository, as root:

```bash
git clone https://github.com/Renscal/JellyDownGrader.git
cd JellyDownGrader
sudo JDG_LIBRARY_SHARE=/mnt/jellyfin-media JDG_API_HOST=192.168.1.20 ./deploy/install.sh
```

The script:

1. Installs `ffmpeg` and `python3` (3.11 or newer) from Debian's repositories.
2. Creates the system user `jdg`.
3. Copies the worker to `/opt/jdg/worker`, leaving tests out.
4. Creates a subtitle environment at `/opt/jdg/subs-venv` with faster-whisper (pinned `av<16`).
5. Writes `/etc/jdg/jdg.toml` from the example, with a new random API token, paths set for this install, and `root:jdg` ownership at mode `0640`. An existing config is kept.
6. Installs `/etc/systemd/system/jdg.service`, enables it, and starts it.
7. Prints the API token. Enter it in the plugin's settings.

Options, set as environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `JDG_LIBRARY_SHARE` | `/mnt/jellyfin-media` | Mount point of the library share. The service won't start until it's mounted. |
| `JDG_API_HOST` | `127.0.0.1` | Address the plugin API binds to. Use the Debian box's LAN address so Jellyfin can reach it. |
| `JDG_API_PORT` | `8787` | Port of the plugin API. |
| `JDG_SUBTITLES` | `1` | `0` skips faster-whisper and turns subtitles off. |
| `JDG_NO_START` | `0` | `1` installs and enables the service without starting it. |

The script is safe to re-run. It refreshes the code and the unit, and keeps the existing config and state.

### Service

```bash
systemctl status jdg          # state
journalctl -u jdg -f          # live log
sudo systemctl restart jdg    # after a config change
```

The unit runs as `jdg`, restarts on failure after 15 seconds, and is limited by systemd hardening: it can write only to `/var/lib/jdg`, `/var/cache/jdg/scratch` and the library share. It won't start until the share is mounted (`RequiresMountsFor`).

### Files

| Path | Contents |
|---|---|
| `/opt/jdg/worker` | Worker code |
| `/opt/jdg/subs-venv` | Subtitle environment |
| `/etc/jdg/jdg.toml` | Configuration, including the API token |
| `/var/lib/jdg/state.db` | Job queue |
| `/var/cache/jdg/scratch` | Working copies |
| `/etc/systemd/system/jdg.service` | Service unit |

### Uninstall

```bash
sudo ./deploy/uninstall.sh
```

This stops the service and removes the unit and `/opt/jdg`. It keeps the config, state and scratch directories.

### Testing the install script without root

Set `JDG_SKIP_SYSTEM=1` along with the path overrides (`JDG_ROOT`, `JDG_ETC`, `JDG_STATE`, `JDG_CACHE`, `JDG_UNIT_DIR`) to exercise the script in a scratch directory.

## Development

Run the unit tests from the repository root:

```bash
python3 -m unittest discover -s worker/tests -t worker -v
```

The tests cover queue ordering, encode command construction, output verification rules, the stress gate and config loading. Unit tests do not run ffmpeg. The end-to-end test does, and is skipped when no ffmpeg is found.

## Status

| Area | Status |
|---|---|
| Queue ordering (movies first, series by recency / 7-day popularity) | Done, tested |
| Encode command builder (H.264 720p, single AAC audio track, browser-safe) | Done, tested. Takes the ffmpeg binary as a parameter. End-to-end run on a generated clip passes. |
| Stress gate (hysteresis, playback pause) | Done, tested |
| Config loader (TOML, defaults, unknown-key errors) | Done, tested |
| Verification (720p, H.264, one default AAC track, duration, full decode) | Done, tested, including end-to-end. Subtitle VTT checks not yet added. |
| Original lifecycle: staged write, atomic swap, recovery (`jdg/swap.py`) | Done, tested |
| Library refresh timing (movies each, episodes per season or on user pause) | Done, tested |
| Worker job loop, SQLite queue, pausable encoder, HTTP API | Done, tested, including real-media pipeline runs |
| Subtitles: WebVTT output, faster-whisper transcription, sidecars swapped in with the video | Done. Real Danish speech test passes with the `small` model. |
| Subtitles: Danish translation (NLLB) | Code done, tested with a stub. Real model not run yet. |
| Jellyfin plugin: settings page, queue page, admin API, queue builder | Built. C# ordering rules unit-tested (4 xUnit tests). Not run in a live Jellyfin server yet. |
| Storage saved on the settings page (deleted media drops out) | Done, tested (worker unit tests and plugin build) |
| Jellyfin plugin packaging (meta.json and zip) | Not started |

**Known blockers on the development machine:**

- The system `ffmpeg` package needs `libjxl` 0.13, but the system has 0.12, and `libjxl` is pinned in `/etc/pacman.conf` for Hyprland. Resolved: a private ffmpeg 9.1 is built into `~/.local/bin` (libx264 enabled, libjxl disabled). Point `paths.ffmpeg` and `paths.ffprobe` at it.
- `dotnet` is not in the system packages. A user-level .NET 10 SDK is installed in `~/.dotnet` and builds the plugin.
- No Jellyfin server runs on this machine, so the plugin hasn't been loaded in a live server. Its dashboard pages and the Playback Reporting query are untested against a real Jellyfin.

**Running the end-to-end test with the private build:**

```bash
JDG_FFMPEG=$HOME/.local/bin/ffmpeg JDG_FFPROBE=$HOME/.local/bin/ffprobe \
  python3 -m unittest discover -s worker/tests -t worker
```

The end-to-end test is skipped when ffmpeg isn't found.

## Open questions

- **Unprocessed items.** Per your choice, items the plugin hasn't finished are playable from the original. That original may need a server transcode in a browser. This is the one case where playback can still cost server work.
- **Item identity in Jellyfin.** The output is MP4, so the filename or container can change, which may reset watched state. Keeping the base filename should help. This needs checking on a real item.
- **Hardware for Danish translation.** The NLLB model needs enough CPU or GPU on the worker.

## Licence

Released into the public domain under the [Unlicense](https://unlicense.org) (see `LICENSE`). Anyone may use, copy, modify and distribute it for any purpose, with no warranty.
