# Backlog

Future-only gaps and opportunities worth revisiting. Capture recurring friction,
meaningful risk or cost, unresolved decisions, or concrete revisit triggers.
Fix simple, quick, or blocking issues inline when within the active task's scope.

## Conventions

- **Entry:** state **What** and **Why or evidence**. Add **Next** (a useful first
  action) or **Revisit when** (a concrete gate) where helpful; no fixed template
  is required.
- **Evidence:** date and source volatile claims. Support causal or performance
  claims with measurements, or label them **hypothesis, unmeasured**.
- **Delegation:** agents can execute entries directly. Recording a candidate does
  not expand the active task or select a roadmap priority. Use an issue when
  persistent discussion or coordination helps; no mandatory graduation step.
- **Ownership:** keep cross-repository work with the capability-owning repository.
  If an issue owns the details, retain only a useful linked summary here; avoid
  parallel checklists. Keep private evidence out of public entries and issues.
- **Closure:** reconcile affected entries as work lands. Remove resolved concerns,
  retain unresolved remainders, and preserve durable rationale in its owning
  reference. Roadmap records selected direction; Git and PRs hold routine shipped
  history. Revisit the broader list during prioritization or when stale entries
  impede work.
- **Queue marker:** a line `Queue: ready (verified <short-sha>, YYYY-MM-DD)` in an
  entry means the maintainer approved it for unattended agent work after its
  premise was verified at that commit. Only the maintainer's triage adds it;
  agents never add it on their own. Remove it when the premise changes or the
  entry needs a decision.

The earlier working menu supplied these candidates; they are not package-version
promises.

## Open

### Focus extraction and reprocessing polish

- **What**: tighten focused extraction, consider an explicit item cap, and make
  cached-transcript reprocessing easier after prompt changes.
- **Why or evidence**: the previous Roadmap recorded an undated focus-prompt spot-check with
  nine items for a narrow request; retry already reuses cached transcripts, avoiding
  another STT charge. Source rechecked on 2026-12-09: `retry --focus` already
  loads cached transcript/metadata and sets STT cost to zero. The remaining
  question is extraction quality and any needed batch/version selection, not
  whether cached reprocessing exists. The original nine-item case was not rerun.
- **Next**: reproduce the focus case, then change one prompt or interface behavior
  at a time and compare the resulting notes.

### Near-duplicate callouts across reprocessed notes

- **What**: consider flagging substantially similar callouts across versions of one video.
- **Why or evidence**: search collapses exact repeats across source notes. Retries can
  produce similar excerpts with different wording or context, which remain separate results.
- **Revisit when**: examples of near-duplicates make search or review noisy enough
  to justify comparing similar text.

### Search and note-hygiene extensions

- **What**: consider stats slicing, older prompt-version checks in `doctor`,
  speaker links, tags, and optional search controls such as regex.
- **Why or evidence**: the current CLI exposes a fixed stats view and grep-based
  search (case-insensitive AND-of-token substring matching in `GrepMatcher`);
  these were candidate conveniences in the earlier roadmap, without a
  measured user need for each.
- **Revisit when**: usage shows a concrete missed query, confusing note, or
  repeated manual step. Select one narrow improvement then.

### Embedding search

- **What**: consider an embedding matcher alongside grep.
- **Why or evidence**: conceptual variants may be missed by grep, but the benefit
  for this corpus has not been measured and embeddings can add noise.
- **Revisit when**: actual grep queries repeatedly miss known useful callouts.

### Cross-source and input expansion

- **What**: investigate a brief across sources or support beyond YouTube.
- **Why or evidence**: a cross-source view was a long-term thesis in the earlier
  roadmap; non-YouTube input requires changing the current source boundary.
- **Revisit when**: digest proves useful for one source and the user's actual
  content mix warrants a separate integration or provider design.

### Optional automation and presentation

- **What**: consider watch mode, pull-quote formatting, a demo asset, or a CI
  badge when they serve a concrete usage need.
- **Why or evidence**: watch mode conflicts with the current no-background-runs
  boundary; the others were unscheduled polish ideas in the earlier roadmap.
- **Revisit when**: queue freshness, repeated sharing, or onboarding friction
  demonstrates the respective need.

### End-to-end paid-pipeline coverage

- **What**: exercise save, focused retry, and search in one integration run.
- **Why or evidence**: the offline suite cannot establish behavior of the real
  paid APIs and rendered Obsidian output together. As of 2026-12-09, the only
  `PODSAVE_INTEGRATION` test exercises AssemblyAI transcription from a supplied
  audio file. Enabling it does not exercise YouTube download, real OpenAI
  extraction, note publication, retry, or search as one pipeline.
- **Next**: scope one short-video case and run it only when a non-trivial pipeline
  change justifies the cost, following [Operations](../system/OPERATIONS.md#local-verification).

### Cost and budget guardrails

- **What**: consider a monthly spend warning in stats and an optional pre-run cap.
- **Why or evidence**: the pipeline uses paid STT and extraction APIs; the earlier
  Roadmap identified cost visibility as a possible control. No budget threshold
  or enforcement policy has been selected. Reconcile the [recorded estimates](../system/ARCHITECTURE.md#cost-model) against provider billing before setting
  a threshold; unknown costs and older entries can leave the total incomplete.
- **Revisit when**: actual spending or surprise charges justify a limit. Define
  whether the cap warns or blocks and how retries count before building it.

### Static type verification

- **What**: evaluate stricter type checking as a local or CI check.
- **Why or evidence**: the earlier roadmap notes that code is type-hinted but
  mypy is not enforced; the current `pyproject.toml` and CI gate still omit a
  type checker (2026-12-09). That is a candidate, not evidence of an existing type bug.
- **Next**: try the checker against current code and assess actionable findings
  and maintenance cost before making it a gate.

### Search results notes feed back into search

- **What**: `search --write` notes are tagged `podsave`, so later searches index
  them as source notes with an empty `video_id`. A matching timestamped quote then
  makes `search` exit 1 with `invalid video id: ''`, and other matches show up
  twice. The results note's `title` frontmatter is also invalid YAML for queries
  containing an apostrophe.
- **Why or evidence**: reproduced 2026-12-16 at cfe29e9 with a temporary
  `PODSAVE_HOME` and vault: `search memory --write` exits 0, then `search memory`
  exits 1. `index.walk_vault` accepts any note tagged `podsave`
  (`search/index.py:90-93`), and `search/render.py` tags results notes `podsave`
  and `podsave/search`.
- **Next**: exclude `podsave/search` notes in `walk_vault`, emit the title with
  `_yaml_quote`, and add a write-then-search CLI regression test plus a title
  round-trip test covering `'`, `"` and `\`.

Queue: ready (verified cfe29e9, 2026-12-16)

### Isolate every test from the default state directory

- **What**: test isolation is opt-in (`podsave_home`).
  `test_save_rejects_playlist_url_with_clean_error` runs without it and appends a
  failed `RunRecord` to the default `~/.podsave/processed.jsonl` on every local
  run.
- **Why or evidence**: on 2026-12-16 at cfe29e9, a full-suite run with
  `PODSAVE_HOME` set to an empty temporary directory left a
  `playlist?list=PLabc123` failure record there.
- **Next**: make `PODSAVE_HOME` and `PODSAVE_VAULT_PATH` isolation autouse in
  `tests/conftest.py`, keep `podsave_home` returning the same path, and add a
  guard test that `paths.get_home()` resolves under `tmp_path`.

Queue: ready (verified cfe29e9, 2026-12-16)

### Quote timestamp snapping mismatches contractions and repeated phrases

- **What**: `_refine_quote_timestamps` (`pipeline/extract.py:183-235`) splits the
  quote into tokens but compares them against whole normalized transcript words,
  so "don't" (normalized `"don t"`) never equals the quote token `"don"`. The
  four-word fallback also takes the first match anywhere in the transcript and
  ignores the model's `start_ms`.
- **Why or evidence**: offline reproduction on 2026-12-16 at cfe29e9: "I don't
  think scaling…" kept the coarse 590000 ms (true start 600200 ms), and a
  paraphrased quote at about 50:00 snapped to 10300 ms.
- **Next**: tokenize transcript words the same way as the quote, keeping a
  token-to-word map; accept the match nearest the model timestamp and reject
  fallback matches more than ±5 minutes away. Add both cases as red tests.

Queue: ready (verified cfe29e9, 2026-12-16)

### Drain stops on unwrapped transcription and cache errors

- **What**: `drain` continues only past a `PodsaveError` (`cli.py:430`). An
  `httpx` transport error during AssemblyAI polling, a corrupt cached transcript
  JSON, or an `OSError` while writing the note escapes as a raw traceback and
  abandons the rest of the queue.
- **Why or evidence**: reproduced 2026-12-16 at cfe29e9 with fakes and a queue of
  [bad, good]: both `httpx.ConnectError` and a truncated cached `<id>.json` exit 1,
  leave both URLs queued and write 0 notes.
- **Next**: wrap these at the transcribe, transcript-store and note-write
  boundaries as `PodsaveError` subclasses with a recovery hint, without adding a
  direct `httpx` dependency (catch broadly at the AssemblyAI boundary and re-raise
  as `TranscriptionError`), and add the two drain regression tests. Persisting
  the AssemblyAI transcript id is a separate change.

Queue: ready (verified cfe29e9, 2026-12-16)
