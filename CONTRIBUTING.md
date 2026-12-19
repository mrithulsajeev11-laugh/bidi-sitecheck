# Contributing

Reproduce the issue using a synthetic HTML example whenever possible; do not
include customer information, production credentials, or proprietary website
assets. Describe expected and actual findings, operating system, and Python
version. Tests should use local files and must not send requests to external
services. Keep heuristics conservative, document false positives, and distinguish
static findings from real browser results.

Run `python3 -m unittest discover -s tests -v` before proposing a change.
Add a regression test for new checks or fixes.
