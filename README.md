# Bidi Sitecheck

Local regression checks for multilingual websites — especially Arabic/English
and other right-to-left/localized websites. Dependency-free static checks,
with an optional experimental Chromium runner for trusted local exports.

**Status:** 0.2.0 alpha. Automated static checks passed on Python 3.10, 3.12,
and 3.14; the experimental Chromium runner passed all 27 tests, including
both browser integration tests, on Ubuntu with Python 3.12. See [validation evidence](VALIDATION.md).
This project inspects built HTML on your
computer, does not collect analytics, and does not change your site. It is an
additional quality gate, not a standards conformance replacement.

## Why

Localized sites can look correct in one language while losing translated
routes, retaining left-to-right text assumptions, or breaking navigation in
another language. Bidi Sitecheck reports a compact, actionable list of these
issues before deployment. It works with sites exported from a builder, static
site generators, or plain HTML.

## Quick start

Python 3.10 or newer is required. Clone the project (or download the source archive from Releases):

```sh
git clone https://github.com/mrithulsajeev11-laugh/bidi-sitecheck.git
cd bidi-sitecheck
```

From the project directory:

```sh
python3 -m bidi_sitecheck examples/site --locale-pair en ar --locale-navigation
python3 -m bidi_sitecheck examples/site --locale-pair en ar --format json
python3 -m bidi_sitecheck examples/site --locale-pair en ar --format html --output report.html
```

Open the generated report in your browser. Existing files are never overwritten.
After installing the project locally using `pip install .`, the equivalent
command is `bidi-sitecheck`. The runtime only uses Python's standard library;
packaging needs setuptools. Static mode does not request remote URLs.

## Try it in three minutes

Run the clean fixture above, then compare it with an intentionally broken one:

```sh
python3 -m bidi_sitecheck examples/broken --locale-pair en ar --locale-navigation --fail-on none
```

Verified output from the included fixtures:

| Fixture | HTML pages | Errors | Warnings | Hints |
|---|---:|---:|---:|---:|
| `examples/site` | 2 | 0 | 0 | 0 |
| `examples/broken` | 3 | 1 | 8 | 2 |

Example findings from the broken fixture: `RTL_ROOT`, `DUPLICATE_ID`, `LOCAL_LINK`, and `MISSING_FRAGMENT`. These are synthetic test sites, not customer data or evidence of real-world adoption.

**Have a bilingual or RTL project?** [Share early-adopter feedback](https://github.com/mrithulsajeev11-laugh/bidi-sitecheck/issues/1). A minimal synthetic example is enough; please don't share confidential project files or personal data.

## Optional browser regression checks (experimental)

For your own trusted local HTML and JavaScript only:

```sh
python3 -m pip install '.[browser]'
python3 -m playwright install chromium
bidi-sitecheck examples/switch --browser --width 390 --width 1280 \
  --scenarios examples/switch/scenarios.json --format html --output switch-report.html
```

Set `--chromium /path/to/chromium` to use an existing compatible executable.
The runner starts an ephemeral loopback file server, uses fresh browser
contexts, rejects nonlocal HTTP and WebSocket requests and non-GET/HEAD
requests, disables service workers, and does not send forms or messages
intentionally. The runner is **not a security sandbox**; do not execute
untrusted websites or projects with confidential files in the server root.
External libraries, fonts and other blocked requests may change layout.
When auditing a single HTML file, the server only serves that file, not its
siblings. For sites with separate assets, point the tool at a dedicated
export directory containing only the files needed for the test.

The report records actual layout viewport and horizontal scroll width,
computed direction, document language, and JavaScript errors observed during
the initial load. It can also run explicit selector-based language-switch
scenarios with expected language, direction, and visible text. A failure to
start the browser is an incomplete run (exit 2), never a pass. Browser-reported
overflow is a review warning; intentionally scrollable carousels may require
manual inspection.

Default: 390px and 1280px, up to 10 pages. Repeat `--width` (maximum five) or
set `--max-pages`. The JSON report records attempted and passed scenario
steps; dependent steps after a failure are not executed. The scenario schema
is illustrated in `examples/switch/scenarios.json`. Selector clicks are opt-in;
only use a known language switch, not checkout or submit controls.

## Checks

| Code | What the check detects |
|---|---|
| PAGE_LANG / RTL_ROOT / INVALID_DIR | Missing page language, likely RTL root direction issue, invalid direction markup |
| RTL_BLOCK | Predominantly RTL text within an LTR text block; manual review hint |
| VIEWPORT / PAGE_TITLE | Basic mobile metadata and document title omissions |
| DUPLICATE_ID / MISSING_FRAGMENT | Repeated IDs or missing local anchor targets |
| LOCAL_LINK / EMPTY_LINK | Unresolved local paths or links needing review |
| LOCALE_ROUTE | Different HTML route sets between two locale directories |
| LOCALE_LANG | Page language differs from a conventional two-letter locale directory |
| LOCALE_NAV | Optional: mirrored page has no explicit link to its counterpart |
| LOCALE_DIRECTORY | Missing locale directories |
| IMAGE_ALT / FIELD_LABEL | Missing alt attribute or simple form label/name reference |
| INSECURE_FORM | Explicit HTTP form action |
| WHATSAPP_NUMBER | A malformed international phone number in a wa.me link |
| BASE_URL | Notice when local link checks are skipped due to a base URL |
| BROWSER_VIEWPORT / BROWSER_OVERFLOW / BROWSER_RTL | Experimental rendered-page review |
| BROWSER_JS / BROWSER_LOAD / BROWSER_UNAVAILABLE | Browser errors and incomplete coverage |
| SWITCH_EXPECTATION | Experimental language-switch assertion failure |

Use built output (such as `dist/` or an exported HTML folder), not application
source containing unresolved template markup. The locale-pair option compares
files with matching relative paths within two directly nested directories. It
does not check whether translation text is semantically correct.
`--locale-navigation` opts into checking direct HTML links between mirrored
pages; JavaScript-only language selectors and intentionally different routes
need manual review or explicit browser scenarios.

## Regression baseline

Retain an earlier JSON report and check only newly introduced findings:

```sh
bidi-sitecheck examples/site --locale-pair en ar --format json --output baseline.json
bidi-sitecheck examples/site --locale-pair en ar --baseline baseline.json --fail-on warning
```

Known findings remain in the report. Matching uses file, level, code, message
and occurrence count rather than line number, so moving a line alone does not
cause a new failure. Baselines are not waivers or proof of quality; use the
same configuration and review known findings. Input and browser setup/load
failures cannot be suppressed by a baseline.

### CI and exit codes

Run `python3 -m bidi_sitecheck dist --locale-pair en ar --fail-on warning`
as a CI step. Exit 0 means no findings at the chosen threshold, 1 means the
threshold was met, and 2 means invalid input or unreadable/no HTML.
Default threshold is error. Warnings are reviewable issues; informational
checks should be interpreted by a human. `--fail-on none` still reports input
errors.

JSON output includes `pages`, `summary` and `findings`. Each finding includes
file, line (1-based), level, code and message.

## Limitations

- Static mode does not execute JavaScript or render layout. Optional Chromium
  mode is limited to the recorded local states and viewport widths, not real
  devices, full accessibility, other browser engines, external link
  availability, server-side workflows, or real booking/payment tests.
- Route matching assumes mirrored file paths. Intentionally different URLs
  and server or SPA routes may trigger review warnings.
- The HTML parser is not an HTML5 browser engine. Malformed markup and
  implicit end tags may be interpreted differently.
- Language and direction heuristics can produce false positives for mixed
  scripts, explicit overrides and dynamically translated UI. Manual review is
  required.
- Label and image checks identify attribute-level omissions, not full WCAG
  conformance or accessible-name correctness. Do not rely on this tool for
  accessibility or security certification.
- Report findings can include local file paths and link text. Keep reports
  private until you verify they contain nothing confidential.

## Development

```sh
python3 -m unittest discover -s tests -v
# After Chromium is installed:
BIDI_TEST_CHROMIUM=auto python3 -m unittest discover -s tests -v
```

A manually triggered GitHub Actions quality workflow is included. Its first
run passed all four jobs; review the workflow before enabling it in another repository.

## How it fits with existing tools

Use the [W3C Internationalization Checker](https://validator.w3.org/i18n-checker/)
for its broader internationalization checks, [axe-core](https://github.com/dequelabs/axe-core)
for automated accessibility testing, and [Playwright](https://playwright.dev/python/docs/emulation)
for comprehensive custom browser tests. Bidi Sitecheck aims to make a smaller
pre-launch routine convenient across direction, routes, local links and language
switch regression. It does not claim unique features or replace these tools.

Pull requests for reproducible bugs, additional language fixtures, more robust
parsing, and report accessibility are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).
For security concerns, see [SECURITY.md](SECURITY.md).

## References

- [W3C: Structural markup and right-to-left text in HTML](https://www.w3.org/International/questions/qa-html-dir)
- [W3C: Internationalization quick tips](https://www.w3.org/International/quicktips/)

MIT licensed. The project is independently written and is not affiliated with
OpenAI, WhatsApp, or W3C.
