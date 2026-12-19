# Initial validation — 2026-12-19

Environment: Python 3.12.16; Playwright Python 1.62.0 installed; Chromium
wrapper present but its real executable absent.

| Test | Result |
|---|---|
| Unit/integration discovery | 27 tests discovered; 25 passed, 2 Chromium tests skipped |
| Clean bilingual static example | 2 pages, zero findings, warning threshold exit 0 |
| Deliberately broken static examples | 3 pages, 1 error, 8 warnings, 2 review hints |
| Baseline matching and non-overwriting report | Tested |
| Local loopback server rejects hidden/outside/sibling paths | Tested with synthetic files |
| Offline package wheel build and install | Passed |
| Browser unavailable / failure coverage | Tested; reports incomplete, zero renders, exit 2 |
| Chromium rendering and language-switch round trip | **Not verified**; two attempted tests could not start browser |
| GitHub Actions workflow | Prepared; not run |

These are local development results, not evidence of adoption or external
review. The included browser fixture and tests are intended for execution
after a real Chromium installation is available.
