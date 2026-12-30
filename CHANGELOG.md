# Changelog

## [0.3.0](https://github.com/davisbuilds/podsave/compare/v0.2.1...v0.3.0) (2026-12-30)


### Features

* run extraction on a ChatGPT plan through Codex CLI ([6fe006c](https://github.com/davisbuilds/podsave/commit/6fe006ca24ee6acbd79b5d56c041af1804d81cda))
* run extraction on a ChatGPT plan through Codex CLI ([84d73fd](https://github.com/davisbuilds/podsave/commit/84d73fd29851e0ff0b349cf4cdc5df64130f3998))


### Bug Fixes

* catch a model the plan lacks before paying for a transcription ([f6b3d22](https://github.com/davisbuilds/podsave/commit/f6b3d229551582d526a7fbe1cf8c78ae5b0626ff))
* check the Codex call podsave really makes, right before making it ([88caa76](https://github.com/davisbuilds/podsave/commit/88caa763a725ddd2133823f2dd9e323571739281))
* price a dry run as an API call when the key is forced but missing ([7f1154c](https://github.com/davisbuilds/podsave/commit/7f1154c8442f05fc2b91d29bed5644883b7200d0))
* reject a Codex CLI too old to extract before paid transcription ([08f4c7f](https://github.com/davisbuilds/podsave/commit/08f4c7fb690abf4e886f6f220ee599baef2a0eba))
* stop Codex when podsave is stopped ([a13bca9](https://github.com/davisbuilds/podsave/commit/a13bca993e6f30f8151d17bde6f69357ae8c6e3c))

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
