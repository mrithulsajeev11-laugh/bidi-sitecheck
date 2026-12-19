# Changelog

## 0.2.0 — 2026-12-19 (alpha)

- Added optional direct language-navigation checks across mirrored routes.
- Added baselines that retain known findings while detecting new regressions.
- Refined local link resolution, language/script heuristics and template handling.
- Added experimental Chromium checks with a local-only HTTP test server,
  explicit language-switch assertions, and coverage reporting.
- Added synthetic switch scenario, regression tests, CI workflow and limitations.
- The initial local environment lacked Chromium; subsequent GitHub Actions
  testing passed all 27 tests, including both Chromium integration tests.
  Browser coverage remains experimental and limited to the tested fixtures.

## 0.1.0 — 2026-12-19 (alpha)

- Initial dependency-free static auditor and bilingual examples.
