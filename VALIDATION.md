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

## GitHub Actions verification — 2026-12-19

[Quality checks run #1](https://github.com/mrithulsajeev11-laugh/bidi-sitecheck/actions/runs/50501353064) on commit `6f9f527864fcd6d4d59dd1bbafd0cf07c12532cd` completed successfully.

| Job | Verified result |
|---|---|
| Static, Python 3.10 | Passed |
| Static, Python 3.12 | Passed |
| Static, Python 3.14 | Passed |
| Chromium, Python 3.12 / Ubuntu | 27 tests passed, zero skipped; both browser integration tests passed |
| Chromium CLI switch scenario at 390px | 1 HTML page; zero errors, warnings, or hints |

The local environment's missing Chromium originally prevented the two browser tests from running. GitHub's installed Chromium resolved that blocker. These results validate the synthetic fixtures and tested behavior only, not real-device compatibility, every website, complete accessibility or security, or developer adoption. The public alpha is available; no external usage or independent review is claimed.
