"""Browser use in extract-taste's measure.mjs and Stageshow's filming scripts.

Real-browser tests use Playwright's Chromium, or a system browser on Linux. They
never start an app installed on macOS, where a killed Chrome leaves a copy on disk.
"""

from concurrent.futures import ThreadPoolExecutor
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

SKILLS = Path(__file__).resolve().parents[2] / "skills"
MEASURE = SKILLS / "extract-taste/measure.mjs"
NODE = shutil.which("node")


def chromium(*, headless=False):
    for cache in (Path.home() / "Library/Caches/ms-playwright", Path.home() / ".cache/ms-playwright"):
        if headless:
            shells = sorted(cache.glob("chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"))
            if shells:
                return str(shells[-1])
        for pattern in ("chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
                        "chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium", "chromium-*/chrome-linux*/chrome"):
            if found := sorted(cache.glob(pattern)):
                return str(found[-1])
    if sys.platform == "linux":
        return shutil.which("google-chrome") or shutil.which("chromium")
    return None


CHROMIUM = chromium(headless=True)
FULL_BROWSER = chromium()


@unittest.skipUnless(NODE, "needs node")
class BrowserTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve() / "work"
        self.tmp.mkdir()

    def write(self, name, text, mode=0o644):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def node(self, *args, chrome=None, **env):
        profiles = self.tmp / "profiles"
        profiles.mkdir(exist_ok=True)
        environment = {**os.environ, "TMPDIR": str(profiles), **env}
        environment.pop("CHROME_PATH", None)
        if chrome:
            environment["CHROME_PATH"] = str(chrome)
        return subprocess.run([NODE, *map(str, args)], env=environment, capture_output=True, text=True, timeout=90)


class MeasureStartTest(BrowserTest):
    def shot(self, body, **env):
        fake = self.write("fake-chrome", f"#!/bin/sh\n{body}\n", 0o755)
        page = self.write("page.html", "<p>hi")
        result = self.node(MEASURE, "shot", page, self.tmp / "out.png", chrome=fake, **env)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(list((self.tmp / "profiles").iterdir()), [])
        return result.stderr

    def test_a_browser_that_stops_at_once_is_reported(self):
        self.assertIn("stopped early (exit 7)", self.shot("exit 7"))

    def test_a_browser_that_cannot_run_is_reported(self):
        fake = self.write("not-a-program", "", 0o644)
        result = self.node(MEASURE, "shot", self.write("page.html", ""), self.tmp / "out.png", chrome=fake)
        self.assertEqual(result.returncode, 1)
        self.assertIn("did not start", result.stderr)

    def test_a_silent_browser_times_out(self):
        self.assertIn("did not answer", self.shot("exec sleep 60", TASTE_START_MS="200"))

    def test_startup_timeout_includes_attaching_to_the_page(self):
        body = """printf '{"id":1,"result":{"targetId":"first"}}\\000' >&4
exec sleep 3"""
        self.assertIn("did not answer", self.shot(body, TASTE_START_MS="300"))

    def test_prefers_playwright_over_installed_chrome(self):
        # Record the executable without allowing any real browser to start.
        guard = self.write("record.cjs", """
            require('node:child_process').spawn = path => { console.log(path); process.exit(0) }
            require('node:module').syncBuiltinESMExports()
        """)
        self.write("Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "")
        binary = "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
        cached = self.write("Library/Caches/ms-playwright/chromium-1260/" + binary, "")
        self.write("Library/Caches/ms-playwright/chromium-999/" + binary, "")
        result = self.node("--require", guard, MEASURE, "shot", "file:///test", self.tmp / "out.png", HOME=str(self.tmp))
        self.assertEqual(result.stdout.strip(), str(cached), result.stderr)

    def test_only_web_and_file_urls_open(self):
        for command in ("site", "shot"):
            for url in ("chrome://version", "javascript:alert(1)", "data:text/html,x", "view-source:http://localhost"):
                with self.subTest(command=command, url=url):
                    result = self.node(MEASURE, command, url, self.tmp / "out", chrome="/usr/bin/false")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("http, https or file URL", result.stderr)


@unittest.skipUnless(CHROMIUM, "needs Playwright's Chromium")
class MeasurePageTest(BrowserTest):
    def together(self, run, cases):
        """Run each case in its own browser at once, because each one mostly waits on fixed pauses.

        Returns finished futures, so each case can report its own error.
        """
        with ThreadPoolExecutor(len(cases)) as pool:
            return [pool.submit(run, case) for case in cases]

    def check(self, templates, lettering="", folder="taste"):
        shutil.copytree(SKILLS / "extract-taste/canvas", self.tmp / folder, dirs_exist_ok=True)
        self.write(f"{folder}/index.html", f"""<!doctype html><title>Test</title><body>
<!-- Feels: plain
{lettering}
Rules:
  - One 1
  - Two 2
  - Three 3
Swaps: none -->
{templates}<script src="canvas.js"></script>""")
        out = self.tmp / ("shots" if folder == "taste" else f"{folder}-shots")
        result = self.node(MEASURE, "check", self.tmp / folder / "index.html", out, chrome=CHROMIUM)
        self.assertIn("Each item alone", result.stdout, result.stderr)
        return result.stdout, out

    @staticmethod
    def piece(identifier, name, text):
        return (f'<template id="{identifier}" data-name="{name}" data-w="300">'
                f"<style>p {{ font-size: 40px }}</style><p>{text}</p></template>")

    def test_check_compares_headlines_and_keeps_shots_in_the_folder(self):
        sentinel = self.write("outside.png", "keep")
        (self.tmp / "shots").mkdir()
        (self.tmp / "shots/a.png").symlink_to(sentinel)
        output, out = self.check(
            self.piece("a", "Palette · a", "Glass house") + self.piece("b", "Fonts · b", "Gla  hou e")
            + self.piece("c", "Type scale · c", "Same   words") + self.piece("d", "Signature · d", "Same words")
            + self.piece("../../escape", "Application · e", "Constructor")
            + self.piece("-escape", "Mark · f", "Constructor"))
        self.assertIn("“same words” is a large line in c, d", output)
        self.assertIn("“constructor” is a large line in ../../escape, -escape", output)
        self.assertEqual(sentinel.read_bytes(), b"keep")
        self.assertFalse((out / "a.png").is_symlink())
        self.assertNotIn("is a large line in a, b", output)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["-escape-2.png", "-escape.png", "a.png", "b.png", "c.png", "d.png"])
        self.assertEqual(list(self.tmp.parent.rglob("escape.png")), [])

    def test_check_accepts_an_image_without_lettering(self):
        cases = (("", {"Fonts", "Type scale"}), ("Lettering: one style", {"Fonts"}), ("Lettering: none", set()))
        runs = self.together(lambda i: self.check(self.piece("a", "Palette · a", "x"), cases[i][0], f"taste-{i}"),
                             range(len(cases)))
        for (lettering, missing), run in zip(cases, runs):
            with self.subTest(lettering=lettering):
                output, _ = run.result()
                self.assertEqual({n for n in ("Fonts", "Type scale") if f"No “{n} ·" in output}, missing)

    def clicked(self, name, body):
        """Serve one page to `site` and return the ids of the buttons it clicked."""
        clicks = []
        # The fixture exercises clicks only. Keep buttons below the hover screenshot threshold.
        page = ("<!doctype html><title>t</title><style>button{height:10px}</style>" + body + """<script>
          document.addEventListener('click', (e) => fetch('/clicked/' + e.target.id))</script>""").encode()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/clicked/"):
                    clicks.append(self.path.rsplit("/", 1)[1])
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(page)

            def log_message(self, *args):
                pass

        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                result = self.node(MEASURE, "site", f"http://127.0.0.1:{server.server_port}/", self.tmp / name, chrome=CHROMIUM)
            finally:
                server.shutdown()
        self.assertEqual(result.returncode, 0, result.stderr)
        return clicks, result.stdout

    def test_only_a_consent_button_in_a_cookie_banner_is_clicked(self):
        cases = {
            "english": (["cookies"], """
          <div class="tracking"><button id="ok">OK</button></div>
          <button id="invite">Accept invitation</button>
          <div role="dialog"><p>We use cookies. Pay now?</p><button id="pay">OK</button><button>Accept and pay</button></div>
          <div style="position:fixed;bottom:0"><p>We use cookies.</p><button id="cookies">Accept all cookies</button></div>"""),
            "other language": (["de"], """<div role="dialog">Pay now? <button id="pay">OK</button></div>
          <div id="cookie-banner" style="position:fixed;inset:0">
            <button id="invite">Accept invitation</button>
            <form><button type="button" id="other">OK</button></form>
            <div role="dialog"><p>Wir verwenden Cookies.</p>
              <button id="de">Alle akzeptieren und schließen</button></div>
          </div>"""),
            "no cookie banner": ([], """<button id="a">Accept</button><div role="dialog">We use cookies. Pay now?<button id="b">OK</button></div>
          <form class="gdpr-newsletter"><button id="agree" type="button">Agree</button></form>
          <div class="cookie-consent-ready"><button id="invite">Accept</button></div>
          <div class="cookie-consent-ready"><main><button id="c">Allow</button></main></div>"""),
        }
        runs = self.together(lambda name: self.clicked(name, cases[name][1]), cases)
        for (name, (expected, _)), run in zip(cases.items(), runs):
            with self.subTest(name):
                clicks, output = run.result()
                self.assertEqual(clicks, expected)
                if name == "english":
                    self.assertIn('Clicked "Accept all cookies"', output)

    @unittest.skipUnless(FULL_BROWSER, "needs a full browser that handles SIGTERM")
    def test_the_browser_quits_cleanly(self):
        log = self.tmp / "exit.txt"
        wrapper = self.write("chrome", f'''#!/bin/sh
"{FULL_BROWSER}" "$@" & pid=$!
for arg do
  case "$arg" in --user-data-dir=*) profile=${{arg#*=}} ;; esac
done
trap 'asked=1; kill $pid' TERM
wait $pid; code=$?
[ -n "$asked" ] && {{ wait $pid; code=$?; }}
sleep 0.75
[ -d "$profile" ] && echo "asked=$asked code=$code" > "{log}"
''', 0o755)
        result = self.node(MEASURE, "shot", self.write("page.html", "<p>hi"), self.tmp / "out.png", chrome=wrapper)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(log.read_text().strip(), "asked=1 code=0")
        self.assertEqual(list((self.tmp / "profiles").glob("taste-*")), [])


class StageshowLaunchTest(BrowserTest):
    PLAYWRIGHT = """
      import { appendFileSync } from 'node:fs'
      const log = (line) => appendFileSync(process.env.LOG, line + '\\n')
      process.on('exit', (code) => log('exit ' + code))
      export const chromium = { launch: async (options) => {
        log(JSON.stringify(options))
        if (process.env.REFUSE) throw new Error('missing')
        return { close: async () => { await new Promise((r) => setTimeout(r, 50)); log('closed') } }
      } }"""

    def run_script(self, body, **options):
        shutil.copy(SKILLS / "stageshow/scripts/browser.mjs", self.tmp / "browser.mjs")
        package = "node_modules/playwright-core/"
        self.write(package + "package.json", '{"type": "module", "exports": "./index.js"}')
        self.write(package + "index.js", self.PLAYWRIGHT)
        log = self.write("log.txt", "")
        script = self.write("run.mjs", f"""import * as api from './browser.mjs'
const browser = await api.launch()
const quit = api.quit
{body}""")
        result = self.node(script, LOG=str(log), **options)
        return result, log.read_text().splitlines()

    def test_playwrights_chromium_is_the_default(self):
        _, log = self.run_script("await browser.close()")
        self.assertNotIn("channel", json.loads(log[0]))
        self.assertNotIn("executablePath", json.loads(log[0]))
        _, log = self.run_script("await browser.close()", chrome="/x/chromium")
        self.assertEqual(json.loads(log[0]), {"executablePath": "/x/chromium"})

    def test_a_missing_chromium_says_how_to_install_it(self):
        result, _ = self.run_script("", REFUSE="1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("npx playwright-core install chromium", result.stderr)

    def test_the_browser_closes_before_an_early_exit(self):
        for body, code in (("await quit(browser, 3)", 3), ("throw new Error('boom')", 1),
                           ("quit(browser, 3); throw new Error('target closed')", 3)):
            with self.subTest(body=body):
                result, log = self.run_script(body)
                self.assertEqual((result.returncode, log[1:]), (code, ["closed", f"exit {code}"]), result.stderr)


if __name__ == "__main__":
    unittest.main()
