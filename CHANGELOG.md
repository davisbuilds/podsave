# Changelog

## Unreleased

- Estimate extraction costs using the returned model and token usage. Preserve known
  stage costs on failed runs, flag missing estimates, and record the rates used.
- Collapse exact repeated excerpts from retry notes in search before applying the result limit.
- Skip undecodable Markdown and malformed frontmatter during vault search.

## [0.2.1](https://github.com/davisbuilds/podsave/compare/v0.2.0...v0.2.1) (2026-12-24)


### Bug Fixes

* **cost:** retain known stage estimates on failed runs ([0d498f8](https://github.com/davisbuilds/podsave/commit/0d498f870a2d2275861b6f5248c2be35453ab41f))
* **cost:** retain known stage estimates on failed runs ([3123d12](https://github.com/davisbuilds/podsave/commit/3123d12c70f30f1d607b7c3a1a312b93e1cf996b))
* **drain:** wrap transcription, cache and note-write errors ([df734b9](https://github.com/davisbuilds/podsave/commit/df734b9134c6a46adc9ca06d5e9ab20b5b562906))
* **drain:** wrap transcription, cache and note-write errors ([fa1e9dc](https://github.com/davisbuilds/podsave/commit/fa1e9dc395d180993de0c23752762a847a535a1e))
* **extract:** correct quote timestamp matching ([1548b93](https://github.com/davisbuilds/podsave/commit/1548b9302fa6da83ee301c49270a16ee9feda31a))
* **extract:** correct quote timestamp matching ([46b54dc](https://github.com/davisbuilds/podsave/commit/46b54dce3e4d32ea0eb872183f8ba637b9a7f992))
* **search:** collapse exact repeated excerpts across retry notes ([f79d5a6](https://github.com/davisbuilds/podsave/commit/f79d5a6f1c6236ddc84684bf24807ed402905e14))
* **search:** collapse exact repeated excerpts across retry notes ([15945ac](https://github.com/davisbuilds/podsave/commit/15945ace5df68a5c0880fe479c8510b1d4a95850))
* **search:** emit results-note title as valid YAML ([12e4efd](https://github.com/davisbuilds/podsave/commit/12e4efd41eae265d380f0db70163bc4f6f2c753c))
* **search:** exclude results notes from vault discovery ([b34e85a](https://github.com/davisbuilds/podsave/commit/b34e85a4a0b0d152fb3b23396827db19cd12d363))
* **search:** keep results notes out of search and emit a valid YAML title ([f4819d8](https://github.com/davisbuilds/podsave/commit/f4819d85738110960bb7c41d4c55a2c6e8bddd6c))
* **search:** skip malformed files during vault discovery ([cfe29e9](https://github.com/davisbuilds/podsave/commit/cfe29e985d7a077118a40bf887b09ac2c0ca525f))
* **search:** skip malformed files during vault discovery ([d901f87](https://github.com/davisbuilds/podsave/commit/d901f87cc138a36324f22de137bb05e06f940dc3))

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
