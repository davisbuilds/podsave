# Changelog

## [0.3.0](https://github.com/davisbuilds/podsave/compare/v0.2.1...v0.3.0) (2026-12-30)

### Features

- Extraction can run on a ChatGPT plan: podsave uses Codex CLI when it is signed in with ChatGPT, and an OpenAI API key otherwise. Set `[extraction] auth` to `subscription` or `api_key` to choose one. ([#83](https://github.com/davisbuilds/podsave/pull/83))
- The default extraction model is now `gpt-6.1-terra`. Configs written by earlier versions pin `model = "gpt-5.4-mini"`, which Codex does not offer: they keep using the API key, or stop with an explanation when there is none. Remove that line to use the default model. ([#83](https://github.com/davisbuilds/podsave/pull/83))

## [0.2.1](https://github.com/davisbuilds/podsave/compare/v0.2.0...v0.2.1) (2026-12-24)

### Bug Fixes

- `drain` continues with the rest of the queue after a network error during transcription,
  an unreadable cached transcript or a failed note write. `save` and `retry` show a message
  for these instead of a traceback. ([#77](https://github.com/davisbuilds/podsave/pull/77))
- Failed runs keep the transcription cost already spent. Estimates use the model that
  answered, flag stages with no estimate and record the rates used. ([#68](https://github.com/davisbuilds/podsave/pull/68))
- Quote timestamps are correct for quotes with contractions or a repeated opening
  phrase. ([#76](https://github.com/davisbuilds/podsave/pull/76))
- `search` ignores results notes written by earlier `search --write` runs. They could make
  the next search fail. Results note titles are now valid YAML. ([#75](https://github.com/davisbuilds/podsave/pull/75))
- `search` shows an excerpt repeated across retry notes once, before applying the result
  limit, so totals can be lower. ([#70](https://github.com/davisbuilds/podsave/pull/70))
- `search` skips files it can't decode and malformed frontmatter instead of stopping. ([#71](https://github.com/davisbuilds/podsave/pull/71))

## [0.2.0](https://github.com/davisbuilds/podsave/compare/v0.1.1...v0.2.0) (2026-11-23)


### ⚠ BREAKING CHANGES

* **drain:** A nonempty drain that fails every URL now exits 1. Mixed batches still exit 0. Use drain --json to check both counts.

### Bug Fixes

* **drain:** report failed batches and expose JSON counts ([b2eef26](https://github.com/davisbuilds/podsave/commit/b2eef264c204ed35c6c49a9ab738eb6a2dfc3e46))
* **queue:** require confirmation flag without a terminal ([b94afaf](https://github.com/davisbuilds/podsave/commit/b94afaf3308962fa007e8d7c56572e599c1e2956))
* **queue:** require confirmation flag without a terminal ([4a6fad5](https://github.com/davisbuilds/podsave/commit/4a6fad596a1a69390fdda6bdd460fb21031f8807))

## [0.1.1](https://github.com/davisbuilds/podsave/compare/v0.1.0...v0.1.1) (2026-10-26)


### Bug Fixes

* **deps:** upgrade certifi to 2026.10.19 for the emSign CA distrust ([eb349b6](https://github.com/davisbuilds/podsave/commit/eb349b65a8a843d3c03d72c9bd6e5017404770d3))
