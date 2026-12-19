"""Static HTML auditing with no third-party runtime dependencies."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


RTL_LANGS = {"ar", "fa", "he", "ur", "ps", "dv", "yi", "ckb", "ug", "sd", "syr"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
TEXT_BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "button",
               "label", "blockquote", "figcaption", "td", "th", "option"}
IGNORE_DIRS = {".git", ".venv", "node_modules", "__pycache__", "vendor"}
SKIP_INPUT = {"hidden", "submit", "button", "reset", "image"}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    level: str
    code: str
    message: str


@dataclass
class Element:
    tag: str
    attrs: dict[str, str]
    line: int
    parent: Element | None
    text: list[str] = field(default_factory=list)

    def ancestors(self):
        node = self
        while node is not None:
            yield node
            node = node.parent

    def direction(self):
        for node in self.ancestors():
            direction = node.attrs.get("dir", "").lower()
            if direction in {"ltr", "rtl", "auto"}:
                return direction
            if node.tag == "bdi":
                return "auto"
        return "ltr"

    def language(self):
        for node in self.ancestors():
            if node.attrs.get("lang"):
                return node.attrs["lang"].lower()
        return ""


class Document(HTMLParser):
    def __init__(self, path: Path):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.elements: list[Element] = []
        self.stack: list[Element] = []
        self.ids: dict[str, list[Element]] = {}
        self.feed(path.read_text(encoding="utf-8-sig"))
        self.close()

    def handle_starttag(self, tag, attrs):
        e = Element(tag, {k: v or "" for k, v in attrs}, self.getpos()[0],
                    self.stack[-1] if self.stack else None)
        self.elements.append(e)
        if e.attrs.get("id") and not any(n.tag == "template" for n in e.ancestors()):
            self.ids.setdefault(e.attrs["id"], []).append(e)
        if tag not in VOID:
            self.stack.append(e)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if any(e.tag in {"script", "style", "template"} for e in self.stack):
            return
        for e in self.stack:
            if e.tag in TEXT_BLOCKS or e.tag in {"a", "title"}:
                if e.tag in TEXT_BLOCKS and self.stack[-1].direction() != e.direction():
                    continue
                e.text.append(data)


def rtl_language(value: str) -> bool:
    parts = value.lower().split("-")
    # Explicit script overrides the usual script of a language.
    script = next((p for p in parts[1:] if len(p) == 4 and p.isalpha()), None)
    if script:
        return script in {"arab", "hebr", "thaa", "syrc", "adlm", "nkoo", "mand", "rohg", "samr"}
    return parts[0] in RTL_LANGS


def mostly_rtl(value: str) -> bool:
    counts = Counter(unicodedata.bidirectional(c) for c in value)
    rtl = counts["R"] + counts["AL"]
    strong = rtl + counts["L"]
    return rtl >= 5 and strong > 0 and rtl / strong >= .8


def discover(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    found = []
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORE_DIRS)
        for name in sorted(names):
            path = Path(folder) / name
            if path.suffix.lower() in {".html", ".htm"} and not path.is_symlink():
                found.append(path)
    return sorted(found)


def local_target(root: Path, page: Path, raw: str):
    """Resolve local exported routes without following a target outside the site."""
    try:
        url = urlsplit(raw)
        if url.scheme or url.netloc:
            return None
        decoded = unquote(url.path)
        if not decoded:
            return page
        candidate = (root / decoded.lstrip("/") if decoded.startswith("/") else page.parent / decoded)
        candidate = candidate.resolve()
        candidate.relative_to(root)
        alternatives = [candidate, candidate / "index.html"]
        if not candidate.suffix:
            alternatives.append(candidate.with_suffix(".html"))
        for option in alternatives:
            resolved = option.resolve()
            if resolved.is_relative_to(root) and resolved.is_file():
                return resolved
    except (ValueError, OSError, RuntimeError):
        return None
    return None


def audit(source: Path, pairs: list[tuple[str, str]] | None = None, locale_navigation=False):
    source = source.resolve()
    root = source.parent if source.is_file() else source
    findings: list[Finding] = []
    docs: dict[Path, Document] = {}

    def add(path, line, level, code, message):
        try:
            name = path.relative_to(root).as_posix()
        except ValueError:
            name = path.name
        findings.append(Finding(name, line, level, code, message))

    for path in discover(source):
        try:
            docs[path.resolve()] = Document(path)
        except (OSError, UnicodeError) as exc:
            add(path, 1, "error", "READ_ERROR", f"Cannot read HTML as UTF-8: {exc}")

    for path, doc in docs.items():
        elements = doc.elements
        root_el = next((e for e in elements if e.tag == "html"), None)
        lang = root_el.attrs.get("lang", "") if root_el else ""
        if not lang.strip():
            add(path, 1, "warning", "PAGE_LANG", "Set an appropriate language on <html>.")
        if rtl_language(lang) and root_el.attrs.get("dir", "").lower() != "rtl":
            add(path, root_el.line, "warning", "RTL_ROOT",
                "The page language normally uses RTL script. Review <html dir=\"rtl\">.")
        if not any(e.tag == "meta" and e.attrs.get("name", "").lower() == "viewport"
                   for e in elements):
            add(path, 1, "warning", "VIEWPORT", "No viewport meta tag; check mobile scaling.")
        titles = [e for e in elements if e.tag == "title" and "".join(e.text).strip()]
        if not titles:
            add(path, 1, "warning", "PAGE_TITLE", "No non-empty page title.")
        for key, occurrences in doc.ids.items():
            for duplicate in occurrences[1:]:
                add(path, duplicate.line, "error", "DUPLICATE_ID",
                    f"ID {key!r} occurs more than once.")

        labels = {e.attrs["for"] for e in elements if e.tag == "label" and e.attrs.get("for")
                  and not any(n.tag == "template" for n in e.ancestors())}
        has_base = any(e.tag == "base" and e.attrs.get("href") for e in elements)
        if has_base:
            add(path, 1, "info", "BASE_URL", "Local link checks skipped because this page sets a base URL.")

        for e in elements:
            a = e.attrs
            if any(n.tag == "template" for n in e.ancestors()):
                continue
            if "dir" in a and a["dir"].lower() not in {"ltr", "rtl", "auto"}:
                add(path, e.line, "warning", "INVALID_DIR", f"Invalid direction value {a['dir']!r}.")
            # Only inspect explicit text blocks, and exclude mixed or hidden blocks.
            if (e.tag in TEXT_BLOCKS and e.direction() == "ltr"
                    and not any("hidden" in n.attrs or n.attrs.get("aria-hidden") == "true"
                                or n.tag == "template" for n in e.ancestors())
                    and mostly_rtl("".join(e.text))
                    and (e.tag not in {"button", "label", "option"} or len("".join(e.text).split()) > 1)):
                add(path, e.line, "info", "RTL_BLOCK",
                    "Predominantly RTL text in an LTR block. Review its direction and language.")
            if e.tag == "img" and "alt" not in a:
                add(path, e.line, "warning", "IMAGE_ALT", "Image has no alt attribute.")
            if e.tag in {"input", "select", "textarea"} and a.get("type", "").lower() not in SKIP_INPUT:
                # This is deliberately a presence check, not an accessible-name computation.
                named_by = a.get("aria-labelledby", "").split()
                if not (a.get("aria-label", "").strip() or
                        (named_by and all(i in doc.ids for i in named_by)) or
                        (a.get("id") and a["id"] in labels) or
                        any(n.tag == "label" for n in e.ancestors())):
                    add(path, e.line, "warning", "FIELD_LABEL",
                        "No explicit label or ARIA name reference found for this form control.")
            if e.tag == "form" and a.get("action", "").lower().startswith("http://"):
                add(path, e.line, "warning", "INSECURE_FORM", "Form action uses unencrypted HTTP.")

            if e.tag not in {"a", "area"} or "href" not in a:
                continue
            href = a["href"].strip()
            try:
                url = urlsplit(href)
            except ValueError:
                add(path, e.line, "warning", "MALFORMED_LINK", "Could not parse link URL.")
                continue
            if url.hostname == "wa.me":
                number = unquote(url.path).strip("/")
                if not re.fullmatch(r"[1-9][0-9]{6,14}", number):
                    add(path, e.line, "warning", "WHATSAPP_NUMBER",
                        "wa.me path should be an international number of digits only, without '+'.")
            if has_base or url.scheme or url.netloc:
                continue
            if href == "#" or not href:
                add(path, e.line, "info", "EMPTY_LINK", "Empty link target; check whether JavaScript intentionally handles it.")
                continue
            target = local_target(root, path, href)
            if not target:
                add(path, e.line, "warning", "LOCAL_LINK",
                    f"Local link does not resolve in the scanned site: {href!r}.")
                continue
            fragment = unquote(url.fragment)
            # Text-fragment directives aren't element IDs.
            fragment = fragment.split(":~:", 1)[0]
            legacy = target in docs and any(x.tag == "a" and x.attrs.get("name") == fragment
                        and not any(n.tag == "template" for n in x.ancestors()) for x in docs[target].elements)
            if fragment and target in docs and fragment not in docs[target].ids and not legacy:
                add(path, e.line, "warning", "MISSING_FRAGMENT",
                    f"Target element {fragment!r} was not found in static HTML {target.relative_to(root).as_posix()}; it may be generated at runtime.")

    for a, b in pairs or []:
        # Compare equivalent paths beneath two locale roots.
        left, right = root / a, root / b
        if not left.is_dir() or not right.is_dir():
            add(root, 1, "warning", "LOCALE_DIRECTORY",
                f"Expected both locale directories: {a!r} and {b!r}.")
            continue
        left_pages = {p.relative_to(left).as_posix() for p in docs if p.is_relative_to(left)}
        right_pages = {p.relative_to(right).as_posix() for p in docs if p.is_relative_to(right)}
        for route in sorted(left_pages - right_pages):
            add(left / route, 1, "warning", "LOCALE_ROUTE", f"No matching page in {b}/.")
        for route in sorted(right_pages - left_pages):
            add(right / route, 1, "warning", "LOCALE_ROUTE", f"No matching page in {a}/.")
        if locale_navigation:
            for route in sorted(right_pages & left_pages):
                for current, other in ((left / route, right / route), (right / route, left / route)):
                    doc = docs[current]
                    if any(e.tag == "base" and e.attrs.get("href") for e in doc.elements):
                        continue
                    links = [e for e in doc.elements if e.tag == "a" and e.attrs.get("href")
                             and not any("hidden" in n.attrs or n.attrs.get("aria-hidden") == "true"
                                         or n.tag == "template" for n in e.ancestors())]
                    # A link's actual visibility depends on CSS/JS and is not established by this check.
                    if not any(local_target(root, current, e.attrs["href"]) == other for e in links):
                        add(current, 1, "warning", "LOCALE_NAV",
                            f"No explicit HTML link to counterpart {other.relative_to(root).as_posix()!r}; review language navigation.")
        for directory in (left, right):
            # Infer only conventional two-letter directory names, optionally
            # with a BCP 47 region or script. Arbitrary names are route-only.
            if not re.fullmatch(r"[a-zA-Z]{2}(?:-[a-zA-Z0-9]{2,8})*", directory.name):
                continue
            expected = directory.name.lower().split("-")[0]
            for path, doc in docs.items():
                if not path.is_relative_to(directory):
                    continue
                el = next((e for e in doc.elements if e.tag == "html"), None)
                actual = el.attrs.get("lang", "").lower().split("-")[0] if el else ""
                if actual and actual != expected:
                    add(path, el.line, "warning", "LOCALE_LANG",
                        f"Page language {actual!r} differs from locale directory {directory.name!r}.")

    if not docs and not findings:
        add(root, 1, "error", "NO_HTML", "No HTML files were discovered.")
    return len(docs), sorted(findings, key=lambda x: (x.file, x.line, x.code, x.message))


def baseline_flags(findings, previous):
    """Match issue identity without line numbers; preserve multiplicity."""
    counts = Counter((f["file"], f["level"], f["code"], f["message"]) for f in previous)
    flags = []
    for f in findings:
        key = (f.file, f.level, f.code, f.message)
        flags.append(counts[key] > 0)
        counts[key] -= 1
    return flags


def render_html(count, findings, browser=None, flags=None):
    e = html.escape
    rows = "".join(
        f'<tr><td class="{e(f.level)}">{e(f.level)}</td><td>{e(f.file)}:{f.line}</td>'
        f'<td><code>{e(f.code)}</code>{" · known" if flags is not None and flags[i] else " · new" if flags is not None else ""}<br>{e(f.message)}</td></tr>' for i, f in enumerate(findings)
    )
    totals = Counter(f.level for f in findings)
    coverage = ""
    if browser:
        coverage = f"<p>Chromium: {e(browser['status'])}; {browser['rendered']} rendered views; {browser['scenario_passed']}/{browser['scenario_steps_planned']} planned scenario steps passed ({browser['scenario_steps']} attempted); {browser['external_or_write_requests_blocked']} external/write requests blocked.</p>"
        coverage += "<table><thead><tr><th>Page/state</th><th>Width</th><th>Observed language/direction</th><th>Layout width / scroll width</th></tr></thead><tbody>"
        for item in browser["observations"]:
            coverage += f"<tr><td>{e(item['file'])}<br>{e(item['state'])}</td><td>{item['width']}px</td><td>{e(item['lang'])} / {e(item['direction'])}</td><td>{item['viewport']} / {item['scrollWidth']}px</td></tr>"
        coverage += "</tbody></table>"
        if browser["truncated"]:
            coverage += "<p>Only the configured maximum number of pages was rendered.</p>"
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bidi Sitecheck report</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f4f4ef;color:#202720;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:980px;margin:auto;padding:32px 18px}} h1{{font:700 clamp(28px,6vw,48px)/1.1 system-ui;margin:0 0 16px}}
header{{border-bottom:1px solid #c8cec5;padding-bottom:24px;margin-bottom:24px}} .stats{{display:flex;gap:12px;flex-wrap:wrap}}
.stats span{{border:1px solid #c8cec5;background:#fff;border-radius:8px;padding:8px 14px}} table{{width:100%;border-collapse:collapse;background:#fff}}
td,th{{text-align:start;border-bottom:1px solid #ddd;padding:12px;vertical-align:top;overflow-wrap:anywhere}} th{{background:#284438;color:white}}
.error{{color:#a62323;font-weight:700}} .warning{{color:#8b4c00;font-weight:700}} .info{{color:#265675}}
@media(max-width:620px){{table,tbody,tr,td,th{{display:block}}thead{{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}}
tr{{border-bottom:1px solid #c8cec5;padding:12px}}td{{border:0;padding:4px 0}}}} code{{font-size:.9em}}
</style><main><header><h1>Bidi Sitecheck</h1><p>Local website audit · {count} HTML page(s)</p>
<div class="stats"><span>{totals['error']} errors</span><span>{totals['warning']} warnings</span>
<span>{totals['info']} review hints</span>{f'<span>{sum(flags)} known · {len(flags)-sum(flags)} new</span>' if flags is not None else ''}</div></header>
{('<h2>Browser coverage</h2>'+coverage) if browser else '<p>Browser checks were not requested.</p>'}
<h2>Findings</h2>
<table><thead><tr><th>Level</th><th>Location</th><th>Finding</th></tr></thead><tbody>
{rows or '<tr><td colspan="3">No findings from these checks.</td></tr>'}</tbody></table>
<p>Scope: static HTML and explicitly recorded Chromium checks only. This is not a full accessibility, security, translation or booking/payment verification.</p></main></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local checks for multilingual websites")
    parser.add_argument("site", type=Path, help="Local HTML file or built website directory")
    parser.add_argument("--locale-pair", nargs=2, action="append", metavar=("A", "B"),
                        help="Check route parity between two locale directories")
    parser.add_argument("--locale-navigation", action="store_true", help="Also check each mirrored page for a direct language link")
    parser.add_argument("--format", choices=("text", "json", "html"), default="text")
    parser.add_argument("--output", type=Path, help="Write the report to this file (stdout by default)")
    parser.add_argument("--fail-on", choices=("error", "warning", "none"), default="error")
    parser.add_argument("--browser", action="store_true", help="Render trusted local HTML using optional Chromium support")
    parser.add_argument("--width", type=int, action="append", help="Browser viewport width; repeatable (default 390, 1280)")
    parser.add_argument("--max-pages", type=int, default=10, help="Maximum HTML pages to render (default 10)")
    parser.add_argument("--chromium", type=Path, help="Use an already-installed Chromium executable")
    parser.add_argument("--scenarios", type=Path, help="JSON file describing explicit local language-switch tests")
    parser.add_argument("--baseline", type=Path, help="Earlier JSON report; fail only on new findings")
    args = parser.parse_args(argv)
    if not args.site.exists() or not (args.site.is_dir() or args.site.suffix.lower() in {".html", ".htm"}):
        parser.error("site must be an existing directory or HTML file")
    for pair in args.locale_pair or []:
        for name in pair:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                parser.error("locale directory names must be simple path segments")
    if args.scenarios and not args.browser:
        parser.error("--scenarios requires --browser")
    if args.locale_navigation and not args.locale_pair:
        parser.error("--locale-navigation requires --locale-pair")
    if not 1 <= args.max_pages <= 100:
        parser.error("--max-pages must be 1–100")
    widths = list(dict.fromkeys(args.width or [390, 1280]))
    if len(widths) > 5 or any(not 240 <= w <= 2000 for w in widths):
        parser.error("Use up to 5 viewport widths between 240 and 2000 pixels")
    scenarios = []
    if args.scenarios:
        from .browser import load_scenarios
        try:
            scenarios = load_scenarios(args.scenarios)
        except (OSError, ValueError, UnicodeError) as exc:
            parser.error(f"Cannot load scenarios: {exc}")
    count, findings = audit(args.site, args.locale_pair, args.locale_navigation)
    browser = None
    if args.browser:
        from .browser import run_browser
        dynamic, browser = run_browser(args.site, widths, scenarios, args.max_pages, args.chromium)
        findings.extend(dynamic)
        findings.sort(key=lambda f: (f.file, f.line, f.code, f.message))
    totals = Counter(f.level for f in findings)
    flags = None
    if args.baseline:
        try:
            previous = json.loads(args.baseline.read_text(encoding="utf-8"))["findings"]
            if not isinstance(previous, list):
                raise ValueError("findings must be a list")
            flags = baseline_flags(findings, previous)
        except (OSError, ValueError, KeyError, TypeError, UnicodeError) as exc:
            parser.error(f"Invalid baseline: {exc}")
    new_totals = Counter(f.level for i, f in enumerate(findings) if flags is None or not flags[i])
    if args.format == "json":
        result = json.dumps({"pages": count, "summary": dict(totals), "browser": browser,
                            "new_summary": dict(new_totals), "findings": [
                                {**asdict(x), **({"known": flags[i]} if flags is not None else {})}
                                for i, x in enumerate(findings)]},
                            ensure_ascii=False, indent=2)
    elif args.format == "html":
        result = render_html(count, findings, browser, flags)
    else:
        result = "\n".join(
            [f"Checked {count} HTML page(s): {totals['error']} errors, {totals['warning']} warnings, {totals['info']} hints."]
            + ([f"Browser: {browser['status']}; {browser['rendered']} renders; {browser['scenario_passed']}/{browser['scenario_steps']} attempted steps passed; {browser['external_or_write_requests_blocked']} requests blocked."] if browser else [])
            + ([f"Baseline: {sum(flags)} known, {len(flags)-sum(flags)} new."] if flags is not None else [])
            + [f"{f.file}:{f.line}: {f.level.upper()} {f.code}{' (known)' if flags is not None and flags[i] else ''}: {f.message}" for i, f in enumerate(findings)])
    if args.output:
        # Refuse to overwrite any existing file, including website inputs.
        try:
            with args.output.open("x", encoding="utf-8") as file:
                file.write(result + "\n")
        except OSError as exc:
            parser.error(f"Cannot create report: {exc}")
    else:
        print(result)
    # Input/read failures are never suppressible.
    if any(f.code in {"NO_HTML", "READ_ERROR", "BROWSER_UNAVAILABLE", "BROWSER_LOAD", "SCENARIO_INPUT"} for f in findings):
        return 2
    return int((args.fail_on == "error" and new_totals["error"] > 0)
               or (args.fail_on == "warning" and (new_totals["error"] + new_totals["warning"]) > 0))
