"""Optional, bounded Chromium checks for trusted local site exports."""

from __future__ import annotations

import contextlib
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


ALLOWED_SUFFIXES = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".png", ".jpg",
                    ".jpeg", ".webp", ".avif", ".gif", ".svg", ".ico", ".woff", ".woff2",
                    ".ttf", ".otf", ".mp4", ".webm", ".mp3", ".wav", ".txt"}


@contextlib.contextmanager
def local_site(root: Path, only_file: Path | None = None):
    root = root.resolve()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def serve(self, head_only=False):
            try:
                parts = unquote(urlsplit(self.path).path).lstrip("/").split("/")
                if any(p.startswith(".") or p == ".." for p in parts):
                    raise ValueError("Hidden or parent directory")
                path = (root / "/".join(parts)).resolve()
                path.relative_to(root)
                if path.is_dir():
                    path = (path / "index.html").resolve()
                relative = path.relative_to(root)
                if any(part.startswith(".") for part in relative.parts):
                    raise ValueError("Hidden path")
                if path.suffix.lower() not in ALLOWED_SUFFIXES or not path.is_file():
                    raise ValueError("Missing or unsupported file")
                if only_file is not None and path != only_file:
                    raise ValueError("Single-file audit does not serve sibling files")
                with path.open("rb") as f:
                    self.send_response(200)
                    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                    if path.suffix in {".js", ".mjs"}:
                        mime = "text/javascript"
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(path.stat().st_size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    if not head_only:
                        while chunk := f.read(65536):
                            self.wfile.write(chunk)
            except (OSError, ValueError):
                try:
                    self.send_error(404)
                except OSError:
                    pass

        def do_GET(self):
            self.serve()

        def do_HEAD(self):
            self.serve(head_only=True)

        def do_POST(self):
            self.send_error(405)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def load_scenarios(path: Path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("scenarios"), list):
        raise ValueError("Scenario file needs a scenarios list.")
    scenarios = raw["scenarios"]
    if not 1 <= len(scenarios) <= 20:
        raise ValueError("Use 1–20 scenarios.")
    for s in scenarios:
        if not isinstance(s, dict):
            raise ValueError("Each scenario must be an object.")
        if not isinstance(s.get("name"), str) or not 1 <= len(s["name"]) <= 100:
            raise ValueError("Each scenario needs a short name.")
        if not isinstance(s.get("page"), str) or not s["page"]:
            raise ValueError("Each scenario needs a local HTML page.")
        width = s.get("width", 390)
        if type(width) is not int or not 240 <= width <= 2000:
            raise ValueError("Scenario width must be 240–2000 pixels.")
        steps = s.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 10:
            raise ValueError("Each scenario needs 1–10 steps.")
        for step in steps:
            if not isinstance(step, dict) or not isinstance(step.get("click"), str) or not 1 <= len(step["click"]) <= 400:
                raise ValueError("Each step needs a click selector.")
            if not any(k in step for k in ("lang", "dir", "text")):
                raise ValueError("Each step needs at least one assertion.")
            if "lang" in step and (not isinstance(step["lang"], str) or not 1 <= len(step["lang"]) <= 35):
                raise ValueError("Expected language must be a language tag.")
            if "dir" in step and (not isinstance(step["dir"], str) or step["dir"] not in {"rtl", "ltr"}):
                raise ValueError("Expected direction must be rtl or ltr.")
            if "text" in step:
                t = step["text"]
                if (not isinstance(t, dict) or not isinstance(t.get("selector"), str)
                    or not 1 <= len(t["selector"]) <= 400 or not isinstance(t.get("contains"), str)
                    or not 1 <= len(t["contains"]) <= 400):
                    raise ValueError("Text assertion needs selector and contains strings.")
    return scenarios


METRICS = """() => {
  const root = document.documentElement;
  const width = root.clientWidth;
  const scroll = Math.max(root.scrollWidth, document.body?.scrollWidth || 0);
  const candidates = [];
  if (scroll > width + 2) {
    for (const e of document.querySelectorAll('body *')) {
      if (candidates.length >= 5) break;
      const r = e.getBoundingClientRect();
      const s = getComputedStyle(e);
      if (r.width && r.height && s.visibility !== 'hidden' && (r.right > width + 2 || r.left < -2)) {
        candidates.push(e.tagName.toLowerCase() + (e.id ? '#' + e.id.slice(0, 100) : ''));
      }
    }
  }
  return {lang: root.lang, direction: getComputedStyle(root).direction,
          viewport: width, scrollWidth: scroll, candidates};
}"""


ASSERT_STATE = """(expected) => {
  const root = document.documentElement;
  const actual = root.lang.toLowerCase();
  const lang = expected.lang && expected.lang.toLowerCase();
  if (lang && !(actual === lang || (!lang.includes('-') && actual.startsWith(lang + '-')))) return false;
  if (expected.dir && getComputedStyle(root).direction !== expected.dir) return false;
  if (expected.text) {
    const node = document.querySelector(expected.text.selector);
    if (!node || !node.getClientRects().length || getComputedStyle(node).visibility === 'hidden' ||
        !node.innerText?.includes(expected.text.contains)) return false;
  }
  return true;
}"""


def run_browser(source: Path, widths, scenarios, max_pages, executable=None, timeout=8000):
    # Import lazily so all standard static checks remain dependency-free.
    from .cli import Finding, discover, rtl_language

    findings = []
    coverage = {"requested": True, "engine": "Chromium", "status": "incomplete",
                "widths": widths, "pages": 0, "rendered": 0, "scenario_steps": 0,
                "scenario_steps_planned": sum(len(s["steps"]) for s in scenarios),
                "scenario_passed": 0, "external_or_write_requests_blocked": 0,
                "truncated": False, "observations": []}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [Finding(".", 1, "error", "BROWSER_UNAVAILABLE",
                        "Install the optional browser extra and a Chromium browser.")], coverage

    source = source.resolve()
    root = source.parent if source.is_file() else source
    pages = discover(source)
    coverage["pages"] = min(len(pages), max_pages)
    coverage["truncated"] = len(pages) > max_pages

    def add(path, level, code, message):
        findings.append(Finding(path, 1, level, code, message))

    def metrics(page, path, width, state):
        m = page.evaluate(METRICS)
        coverage["observations"].append({"file": path, "width": width, "state": state,
                                        **{k: v for k, v in m.items() if k != "candidates"}})
        if width <= 480 and m["viewport"] > width + 10:
            add(path, "warning", "BROWSER_VIEWPORT", f"{state}, {width}px: layout viewport is {m['viewport']}px.")
        if m["scrollWidth"] > m["viewport"] + 2:
            hint = ", ".join(m["candidates"]) or "no single candidate identified"
            add(path, "warning", "BROWSER_OVERFLOW",
                f"{state}, {width}px: document exceeds layout viewport by {m['scrollWidth'] - m['viewport']}px. Review {hint}.")
        if rtl_language(m["lang"]) and m["direction"] != "rtl":
            add(path, "warning", "BROWSER_RTL", f"{state}, {width}px: {m['lang']} renders with {m['direction']} direction.")

    try:
        with local_site(root, source if source.is_file() else None) as origin, sync_playwright() as pw:
            launch = {"headless": True, "args": ["--disable-background-networking", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]}
            if executable:
                launch["executable_path"] = str(executable)
            browser = pw.chromium.launch(**launch)
            coverage["browser_version"] = browser.version
            try:
                def context(width):
                    ctx = browser.new_context(viewport={"width": width, "height": 900}, device_scale_factor=1,
                                              is_mobile=width <= 480, has_touch=width <= 480,
                                              service_workers="block", accept_downloads=False)
                    def intercept(route):
                        url = route.request.url
                        if url.startswith(origin + "/") and route.request.method in {"GET", "HEAD"}:
                            route.continue_()
                        else:
                            coverage["external_or_write_requests_blocked"] += 1
                            route.abort()
                    ctx.route("**/*", intercept)
                    # Supported by the minimum optional Playwright version.
                    def block_socket(ws):
                        coverage["external_or_write_requests_blocked"] += 1
                        ws.close()
                    ctx.route_web_socket("**/*", block_socket)
                    return ctx

                def open_page(ctx, path, width, state):
                    page = ctx.new_page()
                    page.set_default_timeout(timeout)
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(str(exc)[:180]))
                    response = page.goto(origin + "/" + quote(path, safe="/"), wait_until="load", timeout=timeout)
                    if response is None or response.status >= 400:
                        raise RuntimeError(f"Local page did not load (status {response.status if response else 'unknown'}).")
                    # Wait for fonts/layout up to a bounded interval without networkidle.
                    page.evaluate("() => Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 500))])")
                    metrics(page, path, width, state)
                    return page, errors

                for path in pages[:max_pages]:
                    name = path.relative_to(root).as_posix()
                    for width in widths:
                        ctx = context(width)
                        try:
                            _, errors = open_page(ctx, name, width, "initial")
                            coverage["rendered"] += 1
                            for error in sorted(set(errors))[:3]:
                                add(name, "warning", "BROWSER_JS", f"{width}px: {error}")
                        except Exception as exc:
                            add(name, "error", "BROWSER_LOAD", f"{width}px: {str(exc).splitlines()[0][:200]}")
                        finally:
                            ctx.close()

                for scenario in scenarios:
                    name = scenario["page"]
                    width = scenario.get("width", 390)
                    try:
                        target = (root / name).resolve()
                        local = target.relative_to(root).as_posix()
                        if not target.is_file() or target.suffix.lower() not in {".html", ".htm"}:
                            raise ValueError("Scenario page is not a local HTML file.")
                    except (ValueError, OSError) as exc:
                        add(name, "error", "SCENARIO_INPUT", str(exc))
                        continue
                    ctx = context(width)
                    try:
                        page, errors = open_page(ctx, local, width, scenario["name"] + " start")
                        for i, step in enumerate(scenario["steps"], 1):
                            coverage["scenario_steps"] += 1
                            state = f"{scenario['name']} step {i}"
                            try:
                                page.locator(step["click"]).click()
                                page.wait_for_function(ASSERT_STATE, arg=step, timeout=timeout)
                                coverage["scenario_passed"] += 1
                                metrics(page, local, width, state)
                            except Exception as exc:
                                observed = page.evaluate(METRICS) if not page.is_closed() else {}
                                add(local, "error", "SWITCH_EXPECTATION",
                                    f"{state}: assertion/click failed; lang={observed.get('lang', '?')!r}, direction={observed.get('direction', '?')!r}. {str(exc).splitlines()[0][:160]}")
                                break  # Later assertions depend on this step.
                        for error in sorted(set(errors))[:3]:
                            add(local, "warning", "BROWSER_JS", f"{scenario['name']}: {error}")
                    except Exception as exc:
                        add(local, "error", "BROWSER_LOAD", f"{scenario['name']}: {str(exc).splitlines()[0][:200]}")
                    finally:
                        ctx.close()
            finally:
                browser.close()
        coverage["status"] = "incomplete" if any(f.code in {"BROWSER_LOAD", "SCENARIO_INPUT"} for f in findings) else "completed"
    except Exception as exc:
        add(".", "error", "BROWSER_UNAVAILABLE", str(exc).splitlines()[0][:240])
    return findings, coverage
