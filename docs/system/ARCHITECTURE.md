# Architecture

`podsave` is a single-user CLI that orchestrates four external dependencies (yt-dlp, AssemblyAI, OpenAI, a local Obsidian vault) into one pipeline: `YouTube URL → audio → diarized transcript → top-10 insights → Obsidian note`. No server, no daemon, no database. All state lives in plain files under `~/.podsave/`.

## Layers

```
┌─ CLI (src/podsave/cli.py, Typer) ─────────────────────────────────┐
│   init · save · drain · retry · queue {add,list,edit,…}   │
│   handle_errors → clean exit-1 messages                   │
├─ Pipeline (src/podsave/pipeline/) ────────────────────────────────┤
│   download.probe      yt-dlp --dump-single-json           │
│   download.download_audio  yt-dlp -f bestaudio            │
│   transcribe.transcribe    AssemblyAI universal-3-pro     │
│   extract.extract          OpenAI structured output       │
│   codex.complete           the same, on a ChatGPT plan    │
│   render.render_note       Obsidian-flavored markdown     │
├─ Storage (src/podsave/storage/) ──────────────────────────────────┤
│   config   TOML + env-var overrides                       │
│   queue    plain text, one URL per line                   │
│   transcripts  JSON + .meta.json sidecar per video_id     │
│   log       append-only JSONL of RunRecords               │
│   paths    $PODSAVE_HOME-aware path helpers               │
├─ Utils (src/podsave/utils/) ──────────────────────────────────────┤
│   youtube  URL parsing, playlist detection, video_id      │
│   cost     hard-coded rate constants, estimate() helper   │
│   filenames  NFC-safe filenames + versioned collision     │
├─ Models (src/podsave/models.py) ──────────────────────────────────┤
│   VideoMeta, Insight, ExtractionResult, RunRecord,        │
│   CostEstimate — shared across all layers                 │
└───────────────────────────────────────────────────────────┘
```

## Data flow (happy path)

```
URL
 └─ download.probe ───────────► VideoMeta
     └─ download.check_duration (15m..4h guard)
         └─ transcript_store.has(video_id)?
             ├─ yes → load cached
             └─ no  → download_audio → transcribe.transcribe
                     → transcript_store.save(raw, meta)
                 └─ extract.extract(raw, meta) ──► ExtractionResult
                     └─ render.render_note ──► markdown body
                         └─ note written to vault as `<Channel — Title [Date]>.md`
                             └─ log.append(RunRecord status="complete")
```

Transcripts are the only cache. Re-running the same URL skips download + STT and pays only the extraction tokens. Retrying a `video_id` skips everything but extract + render.

## Command composition

`_process_url(url, force, console)` probes and transcribes the URL or loads a
cached transcript. `save` and each `drain` iteration call it. `_extract_and_render`
extracts and writes the note and also serves `retry` after it loads the cache.

`_track_run` appends one `RunRecord` for each processing attempt. Each paid stage
updates that record as usage becomes available. The outer command controls the
exit behavior. `drain` keeps going after a `PodsaveError`, and `save` and `retry`
surface it as a clean exit-1.

## External state

| Path | Purpose | Lifecycle |
|------|---------|-----------|
| `~/.podsave/config.toml` | API keys, vault path, extraction access and model | Created by `init`, edited by user |
| `~/.podsave/queue.txt` | URL queue | Appended to; symlinked from repo on `init` |
| `~/.podsave/transcripts/<id>.json` | Raw AssemblyAI response | Written once per video, reused forever |
| `~/.podsave/transcripts/<id>.meta.json` | `VideoMeta` snapshot | Written with transcript |
| `~/.podsave/processed.jsonl` | Every run's `RunRecord` | Append-only, audit trail |
| `~/.podsave/tmp/` | Audio download scratch | Deleted after transcription (finally block) |
| `<vault>/<Channel — Title [Date]>.md` | Final output | New file per run, collision → `(v2)`, `(v3)`, … |

`$PODSAVE_HOME` overrides `~/.podsave/` (every test gets its own through the `podsave_home` fixture). `PODSAVE_OPENAI_API_KEY`, `PODSAVE_ASSEMBLYAI_API_KEY`, `PODSAVE_VAULT_PATH`, `PODSAVE_EXTRACTION_AUTH`, `PODSAVE_EXTRACTION_MODEL` override the corresponding config fields.

## Error handling

All user-facing errors are `PodsaveError` subclasses with actionable messages (name the file or command to fix the problem). `@handle_errors` on CLI commands converts them to `typer.Exit(1)` with a red `error:` prefix. Inside `drain`, the same errors are caught so the loop can continue.

External exceptions (`subprocess.CalledProcessError`, `FileNotFoundError`, `assemblyai.types.TranscriptError` and any other AssemblyAI SDK or transport error, raw `openai` errors, Codex CLI failures, cached-transcript read/parse/write errors, and `OSError`s while writing the note) get wrapped at each pipeline boundary. Raw tracebacks should never reach end users.

## Cost model

The rate table in `src/podsave/utils/cost.py` is deliberately finite:

- AssemblyAI `universal-3-pro` uses the historical base transcription estimate
  of $0.21/hr against the YouTube metadata duration. If AssemblyAI reports a
  different model, its pricing is unknown. [AssemblyAI launch pricing, 2026-02-03](https://www.assemblyai.com/blog/introducing-universal-3-pro)
- GPT-6.1 Terra uses $1.25/M input, the cache-write rate a new transcript is billed at
  (its base rate is $1.00/M), and $5.00/M output tokens, GPT-5.4 mini $0.75/M and
  $4.50/M, and GPT-5.4 $2.50/M and $15.00/M. Terra and GPT-5.4 apply the published
  long-context multipliers.
  The rate table matches the documented aliases and exact snapshots.
  [GPT-6.1 Terra rates](https://developers.openai.com/api/docs/models/gpt-6.1-terra),
  [GPT-5.4 mini rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini),
  [GPT-5.4 rates](https://developers.openai.com/api/docs/models/gpt-5.4), verified 2026-12-30.
- Extraction on a ChatGPT plan records status `subscription` and $0: it uses plan limits and
  adds no per-token charge. Token counts are kept.

The preview pairs the configured model with heuristic token counts. After an
extraction call, Podsave uses the returned model and usage, including a failed
completion when the SDK exposes it. The OpenAI estimate charges all input at the
standard input rate. Actual bills can differ due to caching discounts, AssemblyAI
add-ons, account terms, or provider attempts without usage receipts.

`RunRecord.cost_usd` contains numeric estimates for known stages and zero STT when
using cached text. `cost_details` records the estimated, cached, `subscription`,
`unknown_usage`, or `unknown_pricing` status, model and usage where available, and the rate source,
date and units. A stage that has yet to start has no entry. Historic records keep
their original numeric estimates and load without `cost_details`. Aggregate
estimates include known costs on failed runs and exclude unestimated stages.

## Non-goals in v1

- No SQLite. JSONL is enough for a single user's history.
- No background scheduler, no watcher, no TUI.
- No multi-provider abstraction beyond thin wrappers — don't grow the provider surface until there's a real second provider to support.
- No incremental writes to the note. One call, one file, one line in the log.
