# Development roadmap

## 0.1.0 — initial alpha

- Static HTML checks and local navigation diagnostics.
- RTL language/direction checks and mirrored locale-route checks.
- Read-only text, JSON and HTML reports.
- Synthetic example sites, regression tests and offline package build.

## 0.2.0 — regression-focused alpha

- Optional mirrored-page language navigation checks.
- Line-independent JSON baseline comparison with known/new findings.
- Fewer false positives for nested direction markup, language-button labels,
  templates and legacy anchors.
- Experimental Chromium rendering and language-switch scenario runner with
  explicit coverage.
- Local server isolation tests and manually triggered quality workflow.
- Initial Chromium verification passed on Ubuntu in GitHub Actions; the
  automated tests do not establish coverage of arbitrary sites or devices.

## Public alpha and next release

- Maintain the GitHub project; check package-name availability separately before
  any future package-registry publication.
- Let a few developers try the tool against their own local exports; collect
  reproducible feedback without collecting their source files or user data.
- Review false positives in restaurant, salon and mixed-language sites.
- Completed: execute the included CI workflow and verify both browser integration tests.
- Completed: document issue-reporting and security-contact practices.

## Candidate improvements (not implemented)

- Account for translated URL maps with explicit route correspondence.
- Better HTML5 parsing, including implicit closing tags.
- Compare static and rendered anchors to reduce dynamic-site false positives.
- Add browser screenshot evidence and a second engine only after validating
  the initial runner.
- More mixed-script fixtures, accessible-name diagnostics and accessible reports.
- Configurable rule suppression; optional GitHub code review integration.

Prioritize evidence of actual user needs over adding features.
