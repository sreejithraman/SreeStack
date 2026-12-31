"""Drive the command center's in-browser behavior in headless Chrome.

Chrome's debugging pipe needs no client package. Each test renders the page to a
file served from a loopback origin and opens it; a republish renders the file
again and reloads the page. These
tests cover tabs, selection, copy prompts, and the view kept across a reload, not
how a Claude artifact frame delivers a new version. Without a usable Chrome the
tests skip locally and fail in CI.
"""

import contextlib
import copy
import fcntl
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

from dashboard_fixture import ISO_TIME, content_name, decision, example, owner, render, revision


DESKTOP = (1280, 800)
PHONE = (390, 844)
REPLY_TIMEOUT = 20
STARTUP_TIMEOUTS = (10, 15)
VIEW_KEY = "command-center-view"

# Each launch of branded macOS Chrome copies its signed app into a code_sign_clone
# folder under /var/folders, and the copy outlives the process, so it comes last.
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PLAYWRIGHT_CHROMES = (
    "chromium-*/chrome-mac*/*.app/Contents/MacOS/*",
    "chromium-*/chrome-linux*/chrome",
    "chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell",
)
PAGE_HARNESS = """
window.pageErrors = [];
addEventListener('error', event => pageErrors.push(event.message));
window.lucide = {createIcons() {
  for (const mark of document.querySelectorAll('i[data-lucide]')) {
    const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    icon.setAttribute('class', mark.getAttribute('class'));
    mark.replaceWith(icon);
  }
}};
"""
BLOCK_STORAGE = """
Object.defineProperty(window, 'sessionStorage', {get() { throw new DOMException('denied', 'SecurityError'); }});
"""
HIDE = """
Object.defineProperty(document, 'hidden', {configurable: true, get: () => %(hidden)s});
Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => %(state)s});
document.dispatchEvent(new Event('visibilitychange'));
"""


def playwright_chromes():
    """Playwright's cached Chromium builds, Chrome for Testing first, newest first."""
    default = "~/Library/Caches" if sys.platform == "darwin" else os.environ.get("XDG_CACHE_HOME", "~/.cache")
    root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or f"{default}/ms-playwright").expanduser()
    for pattern in PLAYWRIGHT_CHROMES:
        yield from sorted(root.glob(pattern), key=lambda path: int(path.relative_to(root).parts[0].rpartition("-")[2]),
                          reverse=True)


def chrome_path():
    candidates = (*map(str, playwright_chromes()), "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", MAC_CHROME)
    return next(filter(None, map(shutil.which, candidates)), None)


class Chrome:
    """A Chrome process spoken to over --remote-debugging-pipe."""

    def __init__(self, executable, profile):
        self.next_id = 0
        self.buffer = b""
        self.events = []
        self.stderr_path = Path(profile) / "chrome-stderr.log"
        commands_read, self.commands = os.pipe()
        self.replies, replies_write = os.pipe()

        def connect_debugging_pipe():
            read_fd = fcntl.fcntl(commands_read, fcntl.F_DUPFD, 5)
            write_fd = fcntl.fcntl(replies_write, fcntl.F_DUPFD, 5)
            os.dup2(read_fd, 3)
            os.dup2(write_fd, 4)
            for fd in {self.commands, self.replies, commands_read, replies_write, read_fd, write_fd} - {3, 4}:
                os.close(fd)

        try:
            with self.stderr_path.open("wb") as stderr:
                self.process = subprocess.Popen(
                    [executable, "--headless=new", "--remote-debugging-pipe", "--no-sandbox", "--no-first-run",
                     "--no-default-browser-check", "--disable-background-networking", "--disable-gpu",
                     "--disable-dev-shm-usage", "--password-store=basic", "--use-mock-keychain",
                     "--disable-extensions", "--enable-logging=stderr", "--log-level=2",
                     f"--user-data-dir={profile}",
                     "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "about:blank"],
                    preexec_fn=connect_debugging_pipe, close_fds=False,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=stderr,
                )
        except Exception:
            os.close(self.commands)
            os.close(self.replies)
            raise
        finally:
            os.close(commands_read)
            os.close(replies_write)

    def _diagnostic(self):
        code = self.process.poll()
        stderr = self.stderr_path.read_text(errors="replace").strip() if self.stderr_path.exists() else ""
        tail = "\n".join(stderr.splitlines()[-10:])
        parts = [f"exit={code}"] if code is not None else [f"pid={self.process.pid}, alive"]
        if tail:
            parts.append(f"stderr:\n{tail}")
        return f" ({', '.join(parts)})"

    def read_messages(self, timeout):
        ready, _, _ = select.select([self.replies], [], [], timeout)
        if not ready:
            return []
        chunk = os.read(self.replies, 1 << 16)
        if not chunk:
            raise ConnectionError(f"Chrome closed its debugging pipe{self._diagnostic()}")
        self.buffer += chunk
        *complete, self.buffer = self.buffer.split(b"\0")
        return [json.loads(message) for message in complete]

    def receive(self, wanted, label, timeout=REPLY_TIMEOUT):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for index, message in enumerate(self.events):
                if wanted(message):
                    return self.events.pop(index)
            self.events.extend(self.read_messages(.05))
        raise TimeoutError(f"{label}{self._diagnostic()}")

    def _send(self, method, session, params, timeout):
        self.next_id += 1
        identity = self.next_id
        message = {"id": identity, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        try:
            os.write(self.commands, json.dumps(message).encode() + b"\0")
        except BrokenPipeError as error:
            raise BrokenPipeError(
                f"Chrome closed its debugging pipe while sending {method}{self._diagnostic()}"
            ) from error
        reply = self.receive(lambda message: message.get("id") == identity, method, timeout=timeout)
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error']}")
        return reply["result"]

    def send(self, method, session=None, **params):
        return self._send(method, session, params, REPLY_TIMEOUT)

    def handshake(self, timeout=REPLY_TIMEOUT):
        return self._send("Browser.getVersion", None, {}, timeout)

    def wait_for_event(self, method, session):
        return self.receive(lambda message: message.get("method") == method and message.get("sessionId") == session, method)

    def close(self, force=False):
        try:
            if force:
                self.process.kill()
                self.process.wait(5)
            else:
                self.process.terminate()
                try:
                    self.process.wait(10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
        finally:
            for attr in ("commands", "replies"):
                fd = getattr(self, attr)
                if fd is not None:
                    setattr(self, attr, None)
                    try:
                        os.close(fd)
                    except OSError:
                        pass



class Page:
    """One tab in its own browser context."""

    def __init__(self, chrome, context, session, url):
        self.chrome, self.context, self.session, self.url = chrome, context, session, url

    def send(self, method, **params):
        return self.chrome.send(method, self.session, **params)

    def run(self, expression):
        """The JSON value of an expression, awaiting a promise."""
        reply = self.send("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in reply:
            raise RuntimeError(reply["exceptionDetails"])
        return reply["result"].get("value")

    def wait_for_load(self):
        self.chrome.wait_for_event("Page.loadEventFired", self.session)

    def navigate(self, url):
        self.send("Page.navigate", url=url)
        self.wait_for_load()

    def reload(self):
        self.send("Page.reload")
        self.wait_for_load()

    def set_viewport(self, size):
        self.send("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)

    def set_visible(self, visible):
        self.run(HIDE % {"hidden": json.dumps(not visible), "state": json.dumps("visible" if visible else "hidden")})

    def click(self, selector):
        self.run(f"document.querySelector({json.dumps(selector)}).click()")

    def selected_tab(self):
        return self.run("document.querySelector('[role=tab][aria-selected=true]').id")

    def selected_decision(self):
        return self.run("document.querySelector('.inbox-row[aria-selected=true]')?.getAttribute('aria-controls') ?? null")

    def visible_panels(self):
        return self.run("[...document.querySelectorAll('[role=tabpanel]:not([hidden])')].map(panel => panel.id)")

    def text(self):
        return self.run("document.querySelector('main').innerText")

    def top_of(self, selector):
        return self.run(f"document.querySelector({json.dumps(selector)}).getBoundingClientRect().top")

    def bring_into_view(self, selector, top):
        self.run(f"document.scrollingElement.scrollTop += document.querySelector({json.dumps(selector)}).getBoundingClientRect().top - {top}")


class FreshPage(SimpleHTTPRequestHandler):
    """Serves each republish uncached, so a reload always gets the new file."""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


browser = None
browser_profile = None
# Chrome gives file:// pages an opaque origin and sometimes drops their sessionStorage on reload.
site = None
server = None


@contextlib.contextmanager
def startup_lock():
    """Serialize Chrome cold-start handshakes across parallel check.py workers."""
    cache_dir = os.environ.get("_SREESTACK_TEST_CACHE")
    if not cache_dir or not Path(cache_dir).is_dir():
        yield
        return
    lock_path = Path(cache_dir) / "chrome-startup.lock"
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _record_startup_note(message):
    print(message, file=sys.stderr)
    cache_dir = os.environ.get("_SREESTACK_TEST_CACHE")
    if cache_dir and Path(cache_dir).is_dir():
        with (Path(cache_dir) / "notes.log").open("a", encoding="utf-8") as notes:
            notes.write(message + "\n")


def start_chrome(executable, timeouts=STARTUP_TIMEOUTS, launcher=Chrome):
    """Launch Chrome and confirm its debugging pipe answers, retrying cold-start stalls."""
    for attempt, timeout in enumerate(timeouts, 1):
        with startup_lock():
            started = time.monotonic()
            profile = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            candidate = None
            try:
                candidate = launcher(executable, profile.name)
                candidate.handshake(timeout=timeout)
                if attempt > 1:
                    elapsed = time.monotonic() - started
                    _record_startup_note(
                        f"Chrome startup recovered on attempt {attempt}/{len(timeouts)} in {elapsed:.1f}s"
                    )
                return candidate, profile
            except BaseException as error:
                elapsed = time.monotonic() - started
                try:
                    if candidate is not None:
                        candidate.close(force=True)
                finally:
                    profile.cleanup()
                if not isinstance(error, (TimeoutError, ConnectionError)) or attempt == len(timeouts):
                    raise
                _record_startup_note(
                    f"Chrome startup attempt {attempt}/{len(timeouts)} failed after {elapsed:.1f}s "
                    f"({error}); retrying"
                )


def setUpModule():
    global browser, browser_profile, site, server
    required = os.environ.get("CI")
    executable = chrome_path()
    if not executable:
        if required:
            raise RuntimeError("CI needs Chrome for the command center tests")
        raise unittest.SkipTest("Chrome is not installed")
    print(f"command center tests use {executable}", file=sys.stderr)
    try:
        browser, browser_profile = start_chrome(executable)
    except OSError as error:
        if required:
            raise
        raise unittest.SkipTest(f"Chrome did not start: {error}")
    try:
        site = tempfile.TemporaryDirectory()
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(FreshPage, directory=site.name))
        threading.Thread(target=server.serve_forever, daemon=True).start()
    except BaseException:
        tearDownModule()
        raise


def tearDownModule():
    global browser, browser_profile, site, server
    active_server, active_site, active_browser, active_profile = server, site, browser, browser_profile
    server = site = browser = browser_profile = None
    with contextlib.ExitStack() as stack:
        if active_profile is not None:
            stack.callback(active_profile.cleanup)
        if active_browser is not None:
            stack.callback(active_browser.close)
        if active_site is not None:
            stack.callback(active_site.cleanup)
        if active_server is not None:
            stack.callback(active_server.server_close)
            stack.callback(active_server.shutdown)



class CommandCenterCase(unittest.TestCase):
    def set_up_site(self):
        self.state = example()
        folder = tempfile.TemporaryDirectory(dir=site.name)
        self.addCleanup(folder.cleanup)
        self.page_file = Path(folder.name) / "command-center.html"
        self.page_url = f"http://127.0.0.1:{server.server_port}/{self.page_file.parent.name}/{self.page_file.name}"

    def setUp(self):
        self.set_up_site()
        self.publish(self.state)

    def publish(self, state):
        self.page_file.write_text(render(state))

    def republish(self, page, state):
        """Publish a new version and reload the open page, as an artifact moves to it."""
        self.publish(state)
        page.reload()

    def open_page(self, size=DESKTOP, before_load="", context=None):
        if context is None:
            context = browser.send("Target.createBrowserContext")["browserContextId"]
            self.addCleanup(browser.send, "Target.disposeBrowserContext", browserContextId=context)
        target = browser.send("Target.createTarget", url="about:blank", browserContextId=context)["targetId"]
        session = browser.send("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        page = Page(browser, context, session, self.page_url)
        page.send("Page.enable")
        page.set_viewport(size)
        page.send("Page.addScriptToEvaluateOnNewDocument", source=PAGE_HARNESS + before_load)
        page.navigate(page.url)
        return page

    def changed(self, update):
        state = copy.deepcopy(self.state)
        update(state)
        return state

    def retitled(self, title="Retitled program"):
        return self.changed(lambda state: state.update(title=title))

    def work(self, state, identity):
        return next(row for row in state["work"] if row["id"] == identity)

    def card(self, identity):
        return f"#work-card-{identity.encode().hex()}"

    def outcome(self, identity, stage, **fields):
        """A self-contained outcome row, with the published layer its stage needs."""
        row = {"id": identity, "title": f"Work {identity}", "repo": "example/exports", "kind": "outcome",
               "finishLine": "land", "state": stage, "owner": owner(f"Owner {identity}"), "checkedAt": "2026-11-02T16:00:00Z"}
        if stage in ("in-review", "ready", "landed"):
            status = {"landed": "merged", "ready": "ready"}.get(stage, "open")
            row["layers"] = [{"id": f"{identity}-L1", "branch": f"branch-{identity}", "status": status,
                              "url": f"https://example.com/exports/pull/{len(identity)}"}]
        return row | fields


class PageTests(CommandCenterCase):
    def test_tabs_and_decisions_select_by_click_and_arrow_keys(self):
        page = self.open_page()
        page.click("#work-tab")
        self.assertEqual(page.visible_panels(), ["work-panel"])
        page.run("document.querySelector('#work-tab').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}))")
        self.assertEqual((page.selected_tab(), page.visible_panels()), ("needs-tab", ["needs-panel"]))
        rows = page.run("[...document.querySelectorAll('.inbox-row')].map(row => row.getAttribute('aria-controls'))")
        page.click(f'.inbox-row[aria-controls="{rows[1]}"]')
        self.assertEqual(page.selected_decision(), rows[1])
        self.assertEqual(page.run("[...document.querySelectorAll('.need.selected')].map(card => card.id)"), [rows[1]])
        page.run(f"document.querySelector('.inbox-row[aria-controls=\"{rows[1]}\"]').dispatchEvent(new KeyboardEvent('keydown', {{key: 'ArrowDown', bubbles: true}}))")
        self.assertEqual(page.selected_decision(), rows[2])
        self.assertEqual(page.run("pageErrors"), [])

    def test_times_in_prose_read_in_local_time(self):
        self.publish(self.changed(lambda state: self.work(state, "W1").update(description="Paused at 2026-11-02T17:00:00Z.")))
        page = self.open_page()
        page.click("#work-tab")
        title, shown = page.run("(time => [time.title, time.textContent])(document.querySelector('.work-description time'))")
        self.assertIn("2026", title)
        for text in (title, shown):
            self.assertNotIn("T17:00", text)
        self.assertEqual(page.run("pageErrors"), [])

    def test_no_utc_time_reaches_the_reader(self):
        stamp = "2026-11-02T17:00:00Z"
        self.publish(self.changed(lambda state: (
            self.work(state, "W1").update(description=f"Paused at {stamp}."), state.update(next=f"Recheck at {stamp}."))))
        page = self.open_page(PHONE, before_load="")
        page.send("Emulation.setTimezoneOverride", timezoneId="Pacific/Honolulu")
        page.reload()
        shown = page.run("""[document.querySelector('main').textContent,
            ...[...document.querySelectorAll('[title], [aria-label]')].flatMap(item => [item.title, item.getAttribute('aria-label') ?? ''])]""")
        leaks = [text for text in shown if ISO_TIME.search(text) or "UTC" in text or re.search(r"\d{4}-\d{2}-\d{2}", text)]
        self.assertEqual(leaks, [])
        day = "#row-decision-" + "W6-D1".encode().hex() + " time"
        self.assertTrue(page.run(f"document.querySelector('{day}').title").startswith("Monday, November 2, 2026"),
                        "a bare date stays its own day west of UTC")
        self.assertEqual(page.run("pageErrors"), [])

    def test_oldest_inbox_link_opens_its_decision_from_either_tab(self):
        page = self.open_page(DESKTOP)
        page.click("#work-tab")
        page.click("[data-oldest-wait] a")
        target = "decision-" + "W6-D1".encode().hex()
        self.assertEqual((page.selected_tab(), page.selected_decision()), ("needs-tab", target))
        self.assertTrue(page.run(f"document.getElementById('{target}').checkVisibility()"))

    def copy_answer(self, page, target):
        page.click(f"{target} .answer-action .copy-prompt")
        return page.run("new Promise(resolve => setTimeout(() => resolve(window.copied)))").splitlines()

    def test_answer_copies_the_picked_option_at_its_revision_or_offers_the_text(self):
        page = self.open_page(PHONE)
        need = decision(self.state, "W5-T")
        target = "#decision-" + "W5-T".encode().hex()
        heading = f'Decision "W5-T" (revision {revision(need)}) in "Export reliability"'
        page.run("navigator.clipboard.writeText = async text => { window.copied = text; }")
        self.assertEqual(page.run(f"document.querySelectorAll('{target} .copy-prompt').length"), 1, "one answer action per decision")
        self.assertTrue(page.run(f"document.querySelector('{target} .answer-action .copy-prompt').disabled"), "no option is recommended")
        page.click(f"{target} .pick:last-of-type input")
        self.assertEqual(self.copy_answer(page, target), [heading, f'Question: "{need["question"]}"', 'I choose option 3: "Scrap"'])
        page.click(f"{target} .pick:first-of-type input")
        self.assertEqual(self.copy_answer(page, target)[::2], [heading, 'I choose option 1: "Merge"'])
        page.run("navigator.clipboard.writeText = async () => { throw new Error('denied'); }")
        page.click(f"{target} .answer-action .copy-prompt")
        manual = page.run(f"new Promise(resolve => setTimeout(() => {{ const box = document.querySelector('{target} .manual-prompt'); resolve([box.hidden, box.value]); }}))")
        self.assertFalse(manual[0])
        self.assertEqual(manual[1].splitlines()[::2], [heading, 'I choose option 1: "Merge"'])
        page.click(f"{target} .pick:last-of-type input")
        self.assertEqual(page.run(f"document.querySelector('{target} .manual-prompt').value").splitlines()[::2],
                         [heading, 'I choose option 3: "Scrap"'], "the text to copy follows the pick")
        self.assertEqual(page.run("pageErrors"), [])

    def test_a_pick_survives_a_republish_until_its_decision_changes(self):
        page = self.open_page(PHONE)
        need = decision(self.state, "W1-D2")
        target = "#decision-" + "W1-D2".encode().hex()
        page.click(f"{target} .pick:last-of-type input")
        self.republish(page, self.retitled())
        page.run("navigator.clipboard.writeText = async text => { window.copied = text; }")
        self.assertEqual(self.copy_answer(page, target)[::2],
                         [f'Decision "W1-D2" (revision {revision(need)}) in "Retitled program"', 'I choose option 2: "Five attempts"'])

        def reworded(state):
            state["title"] = "Retitled program"
            decision(state, "W1-D2")["options"][1]["effect"] = "Reworded effect."
        changed = self.changed(reworded)
        self.republish(page, changed)
        page.run("navigator.clipboard.writeText = async text => { window.copied = text; }")
        self.assertEqual(self.copy_answer(page, target)[::2],
                         [f'Decision "W1-D2" (revision {revision(decision(changed, "W1-D2"))}) in "Retitled program"',
                          'I choose option 1: "Three attempts"'], "a changed decision starts at its recommendation")

    def test_recommended_option_is_picked_and_copied_first(self):
        page = self.open_page(PHONE)
        need = decision(self.state, "W1-D2")
        page.run("navigator.clipboard.writeText = async text => { window.copied = text; }")
        copied = self.copy_answer(page, "#decision-" + "W1-D2".encode().hex())
        self.assertEqual(copied[::2], [f'Decision "W1-D2" (revision {revision(need)}) in "Export reliability"', 'I choose option 1: "Three attempts"'])


EVIDENCE = "#toggle-evidence-" + "W1".encode().hex()


def tiny_png(red):
    """A valid one-pixel PNG, so the page can load and measure it."""
    def chunk(kind, data):
        return len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
    header = (1).to_bytes(4, "big") * 2 + bytes([8, 2, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes([0, red, 0, 0]))) + chunk(b"IEND", b"")


class PictureTests(CommandCenterCase):
    def with_pictures(self, state):
        """W3-D1 gets a three-step sequence and W6-D1's second option a picture, all served beside the page."""
        names = []
        for red in (10, 20, 30, 40):
            content = tiny_png(red)
            names.append(content_name(content, ".png"))
            (self.page_file.parent / "files").mkdir(exist_ok=True)
            (self.page_file.parent / names[-1]).write_bytes(content)
        decision(state, "W3-D1")["pictures"] = {"shape": "sequence", "images": [
            {"image": names[0], "caption": "Open export"}, {"image": names[1], "caption": "Pick a range"}, {"image": names[2]}]}
        decision(state, "W6-D1")["options"][1]["image"] = names[3]
        self.publish(state)
        return names

    def viewer(self, page):
        return page.run("""(() => { const viewer = document.querySelector('.viewer');
            return {open: viewer.open, count: viewer.querySelector('.viewer-count').textContent,
                    caption: viewer.querySelector('figcaption').textContent,
                    src: viewer.querySelector('img').getAttribute('src'), nav: !viewer.querySelector('.viewer-nav').hidden}; })()""")

    def test_a_picture_opens_larger_in_the_page_and_pages_through_its_group(self):
        names = self.with_pictures(self.state)
        page = self.open_page(PHONE)
        target = "#decision-" + "W3-D1".encode().hex()
        loaded = page.run(f"Promise.all([...document.querySelectorAll('{target} .picture img')].map(image => {{ image.loading = 'eager'; return image.decode().then(() => image.naturalWidth); }}))")
        self.assertEqual(loaded, [1, 1, 1], "the page loads its own files")
        page.click(f"{target} .picture")
        shown = self.viewer(page)
        self.assertEqual(shown, {"open": True, "count": "1 of 3", "caption": "Step 1: Open export", "src": names[0], "nav": True})
        page.click(".viewer-next")
        self.assertEqual(self.viewer(page)["caption"], "Step 2: Pick a range")
        page.click(".viewer-previous")
        page.click(".viewer-previous")
        self.assertEqual(self.viewer(page)["count"], "3 of 3", "the group wraps around")
        page.click(".viewer-close")
        self.assertFalse(self.viewer(page)["open"])

        option = "#decision-" + "W6-D1".encode().hex()
        width = page.run(f"document.querySelector('{option} .pick:last-of-type .picture').getBoundingClientRect().width")
        self.assertGreater(width, 200, "an option's picture keeps its width before its lazy image loads")
        page.click(f"{option} .pick:last-of-type .picture")
        self.assertEqual(self.viewer(page), {"open": True, "count": "", "caption": "Hide expired entries", "src": names[3], "nav": False})
        self.assertFalse(page.run(f"document.querySelector('{option} .pick:last-of-type input').checked"),
                         "opening an option's picture does not pick it")
        page.run("document.querySelector('.viewer').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        self.assertFalse(self.viewer(page)["open"], "tapping outside the picture closes it")
        self.assertEqual(page.run("pageErrors"), [])


class ViewTests(CommandCenterCase):
    def prepare_view(self, page):
        page.click("#work-tab")
        page.run("document.querySelector('.collapsible.planned details').querySelector('summary').click()")
        page.click(EVIDENCE)

    def assert_view(self, page):
        self.assertEqual(page.selected_tab(), "work-tab")
        self.assertEqual(page.visible_panels(), ["work-panel"])
        self.assertFalse(page.run("document.querySelector('.collapsible.planned details').open"))
        self.assertTrue(page.run(f"document.querySelector('{EVIDENCE}').parentElement.open"))

    def test_republish_keeps_tab_sections_and_evidence(self):
        page = self.open_page()
        self.prepare_view(page)
        self.republish(page, self.retitled())
        self.assertIn("Retitled program", page.text())
        self.assert_view(page)

    def test_republish_keeps_the_selected_decision(self):
        page = self.open_page()
        target = page.run("document.querySelectorAll('.inbox-row')[3].getAttribute('aria-controls')")
        page.click(f'.inbox-row[aria-controls="{target}"]')
        self.republish(page, self.retitled())
        self.assertIn("Retitled program", page.text())
        self.assertEqual(page.selected_decision(), target)
        self.assertTrue(page.run(f"document.getElementById({json.dumps(target)}).checkVisibility()"))

    def test_removed_decision_falls_back_to_the_first_open_decision(self):
        page = self.open_page()
        rows = page.run("[...document.querySelectorAll('.inbox-row')].map(row => row.getAttribute('aria-controls'))")
        page.click(f'.inbox-row[aria-controls="{rows[2]}"]')
        self.republish(page, self.changed(lambda state: state["decisions"].pop(2)))
        self.assertEqual(page.selected_decision(), rows[0])
        self.assertTrue(page.run(f"document.getElementById({json.dumps(rows[0])}).checkVisibility()"))
        self.assertEqual(page.run("document.querySelectorAll('.inbox-row[tabindex=\"0\"]').length"), 1)

    def test_last_decisions_removed_leaves_a_working_empty_state(self):
        page = self.open_page()
        self.republish(page, self.changed(lambda state: state.update(decisions=[], revisits=[])))
        self.assertIn("No decisions waiting", page.text())
        self.assertIsNone(page.selected_decision())
        page.click("#work-tab")
        self.assertEqual(page.visible_panels(), ["work-panel"])

    def test_settled_details_stay_open_across_republish_on_desktop_and_phone(self):
        rationale = "The shared table already has the required controls."
        basis = "The shared component supports every export history column."
        state = self.changed(lambda state: state.update(
            decisions=[row for row in state["decisions"] if row["status"] in {"answered", "resolved"}]))
        decision(state, "W5-D2").update(rationale=rationale, basis=basis)
        self.publish(state)
        target = "decision-" + "W5-D2".encode().hex()
        summary = f"#{target} .decision-details > summary"
        for size, selector in ((DESKTOP, f"#row-{target}"), (PHONE, "#toggle-resolved-heading")):
            with self.subTest(size=size):
                page = self.open_page(size)
                self.assertIn("No decisions waiting", page.text())
                page.click(selector)
                self.assertIn(rationale, page.text())
                self.assertNotIn(basis, page.text())
                self.assertTrue(page.run(f"document.querySelector('{summary}').checkVisibility()"))
                self.assertIn("Decision details", page.run(f"document.querySelector('{summary}').innerText"))
                page.click(summary)
                self.assertIn(basis, page.text())
                self.republish(page, state | {"title": "Republished decisions"})
                self.assertIn("Republished decisions", page.text())
                self.assertIn(basis, page.text())
                self.publish(state)

    def test_resolved_selection_stays_selected_in_its_new_group(self):
        page = self.open_page()
        target = "decision-" + "W1-D2".encode().hex()
        page.click(f'.inbox-row[aria-controls="{target}"]')

        def resolve(state):
            need = next(row for row in state["decisions"] if row["id"] == "W1-D2")
            need.update(status="resolved", answer="Three retries", basis="Matches the recorded policy.")
        self.republish(page, self.changed(resolve))
        self.assertEqual(page.selected_decision(), target)
        self.assertEqual(page.run("document.querySelector('.inbox-row[aria-selected=true]').closest('.inbox-group').querySelector('.inbox-group-title').innerText").split()[0:2], ["Coordinator", "decided"])

    def test_removed_section_keeps_the_others_as_saved(self):
        page = self.open_page()
        self.prepare_view(page)

        def finish_planned(state):
            state["work"] = [row for row in state["work"] if row["state"] != "planned"]
            for need in state["decisions"]:
                need["blocks"] = [entry for entry in need.get("blocks", []) if entry["id"] != "W4"]
        self.republish(page, self.changed(finish_planned))
        self.assertEqual(page.run("document.querySelectorAll('.collapsible.planned').length"), 0)
        self.assertTrue(page.run(f"document.querySelector('{EVIDENCE}').parentElement.open"))
        self.assertEqual(page.selected_tab(), "work-tab")

    def test_leaving_the_tab_saves_the_view(self):
        page = self.open_page()
        page.click("#work-tab")
        page.set_visible(False)
        saved = page.run(f"JSON.parse(sessionStorage.getItem({json.dumps(VIEW_KEY)})).tab")
        self.assertEqual(saved, "work-tab")

    def test_new_visit_starts_at_needs_you(self):
        page = self.open_page()
        page.click("#work-tab")
        page.reload()
        self.assertEqual(page.selected_tab(), "work-tab")
        second_visit = self.open_page(context=page.context)
        self.assertEqual(second_visit.selected_tab(), "needs-tab")

    def test_corrupt_storage_is_ignored_and_replaced(self):
        for saved in ("{not json", "[]", "null", '"text"', '{"tab": 7, "decision": {}, "sections": 3, "scroll": 4}',
                      '{"tab": "<img>", "sections": {"x": "y"}, "scroll": {"page": {"position": "x", "anchors": 5}}}',
                      '{"scroll": {"page": {"position": 9, "anchors": [1, {"id": 7}, {"id": "needs-tab", "offset": "y"}]}}}',
                      '{"scroll": {"page": {"position": {"toString": null}, "anchors": [{"id": {"toString": null}}]}}}',
                      '{"scroll": {"inbox": {"position": 5, "anchors": [{"id": "x", "offset": {"valueOf": null}}]}}}'):
            with self.subTest(saved=saved):
                seed = (f"if (!sessionStorage.getItem('seeded')) {{ sessionStorage.setItem('seeded', '1'); "
                        f"sessionStorage.setItem({json.dumps(VIEW_KEY)}, {json.dumps(saved)}); }}")
                page = self.open_page(before_load=seed)
                self.assertEqual(page.selected_tab(), "needs-tab")
                self.assertEqual(page.run("pageErrors"), [])
                page.click("#work-tab")
                page.reload()
                self.assertEqual(page.selected_tab(), "work-tab")

    def test_page_works_when_storage_is_unavailable(self):
        full_storage = "Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); };"
        for storage_failure in (BLOCK_STORAGE, full_storage):
            with self.subTest(storage_failure=storage_failure):
                page = self.open_page(before_load=storage_failure)
                self.prepare_view(page)
                page.set_visible(False)
                page.set_visible(True)
                self.republish(page, self.retitled())
                self.assertIn("Retitled program", page.text())
                self.assertEqual(page.selected_tab(), "needs-tab")
                self.assertEqual(page.run("pageErrors"), [])


class ScrollTests(CommandCenterCase):
    def long_state(self):
        def lengthen(state):
            for index in range(10, 45):
                state["work"].append(self.outcome(f"W{index}", ("building", "planned", "in-review")[index % 3], title=f"Extra work {index}"))
        self.state = self.changed(lengthen)
        self.publish(self.state)

    def read_in_work(self, page, identity, top=120):
        page.click("#work-tab")
        page.bring_into_view(self.card(identity), top)

    def lane_of(self, page, identity):
        return page.run(f"document.querySelector({json.dumps(self.card(identity))}).closest('.collapsible').className")

    def test_phone_reading_position_follows_its_card_when_content_is_added_above(self):
        self.long_state()
        page = self.open_page(PHONE)
        self.read_in_work(page, "W20")
        before = page.top_of(self.card("W20"))

        def add_above(state):
            for index in range(50, 54):
                state["work"].insert(0, self.outcome(f"W{index}", "planned", title=f"New work {index}"))
        self.republish(page, self.changed(add_above))
        self.assertIn("New work 50", page.text())
        self.assertAlmostEqual(page.top_of(self.card("W20")), before, delta=1)

    def test_phone_reading_position_moves_to_a_neighbour_when_its_card_is_removed(self):
        self.long_state()
        page = self.open_page(PHONE)
        self.read_in_work(page, "W20", top=0)
        neighbour = page.run(f"document.querySelector({json.dumps(self.card('W20'))}).nextElementSibling.id")
        before = page.top_of("#" + neighbour)

        def remove(state):
            state["work"] = [row for row in state["work"] if row["id"] != "W20"]
        self.republish(page, self.changed(remove))
        self.assertEqual(page.run(f"document.querySelectorAll({json.dumps(self.card('W20'))}).length"), 0)
        self.assertAlmostEqual(page.top_of("#" + neighbour), before, delta=1)

    def test_reading_position_skips_a_card_that_moved_into_a_collapsed_section(self):
        self.long_state()
        page = self.open_page(PHONE)
        page.click("#toggle-stage-planned")
        self.read_in_work(page, "W20", top=0)
        neighbour = page.run(f"document.querySelector({json.dumps(self.card('W20'))}).nextElementSibling.id")
        before = page.top_of("#" + neighbour)
        self.republish(page, self.changed(lambda state: self.work(state, "W20").update(state="planned", title="Parked card")))
        self.assertAlmostEqual(page.top_of("#" + neighbour), before, delta=1)

    def test_every_anchor_gone_clamps_to_the_page_that_remains(self):
        self.long_state()
        page = self.open_page(PHONE)
        self.read_in_work(page, "W35")
        self.republish(page, self.changed(lambda state: state.update(
            work=[self.outcome("W2", "building")], decisions=[], revisits=[], landings=[], waits=[])))
        self.assertEqual(page.run("document.querySelectorAll('.work').length"), 1)
        self.assertLessEqual(page.run("scrollY + innerHeight"), page.run("document.documentElement.scrollHeight"))
        self.assertEqual(page.selected_tab(), "work-tab")

    def wide_board(self):
        self.state["work"] += [dict(copy.deepcopy(self.work(self.state, "W3")), id=f"X{index}", state=state)
                               for index, state in enumerate(("done", "scrapped"))]
        self.state["work"].append(self.outcome("X2", "scrapped"))
        self.publish(self.state)

    def test_board_keeps_its_lane_in_place(self):
        self.wide_board()
        page = self.open_page(DESKTOP)
        page.click("#work-tab")
        page.run("document.querySelector('.stage-board').scrollLeft = 200")
        lane = ".stage-board .collapsible.in-review"
        before = page.run(f"document.querySelector('{lane}').getBoundingClientRect().left")
        self.republish(page, self.changed(lambda state: state["work"].append(self.outcome("X9", "unknown", unknownReason="Forge unavailable"))))
        self.assertEqual(page.run("document.querySelectorAll('.work').length"), 11)
        self.assertGreater(page.run("document.querySelector('.stage-board').scrollLeft"), 0)
        self.assertAlmostEqual(page.run(f"document.querySelector('{lane}').getBoundingClientRect().left"), before, delta=1)

    def test_board_position_survives_a_republish_from_the_other_tab(self):
        self.wide_board()
        page = self.open_page(DESKTOP)
        page.click("#work-tab")
        page.run("document.querySelector('.stage-board').scrollLeft = 200")
        page.click("#needs-tab")
        self.republish(page, self.retitled())
        self.assertIn("Retitled program", page.text())
        page.click("#work-tab")
        self.assertEqual(page.run("document.querySelector('.stage-board').scrollLeft"), 200)

    def test_decision_list_keeps_its_row_when_a_decision_is_added_above_it(self):
        self.state["decisions"] += [dict(copy.deepcopy(self.state["decisions"][0]), id=f"N{index}", question=f"Extra decision {index}") for index in range(20)]
        self.publish(self.state)
        page = self.open_page(DESKTOP)
        page.run("document.querySelector('.inbox-list').scrollTop = 400")
        row = "#row-decision-" + "N10".encode().hex()
        before = page.top_of(row)

        def add_above(state):
            state["decisions"].insert(0, dict(copy.deepcopy(state["decisions"][0]), id="NEWEST", question="A newer decision"))
        self.republish(page, self.changed(add_above))
        self.assertIn("A newer decision", page.text())
        self.assertAlmostEqual(page.top_of(row), before, delta=1)

    def test_settled_history_keeps_its_row_when_a_decision_is_added_above_it(self):
        for identity, heading in (("W5-D2", "resolved-list"), ("W0-D1", "answered-list")):
            with self.subTest(group=heading):
                original = decision(self.state, identity)
                state = self.changed(lambda state: state["decisions"].extend(
                    [dict(original, id=f"HISTORY-{i}", question=f"History decision {i}?") for i in range(24)]))
                self.publish(state)
                page = self.open_page(DESKTOP)
                target = "decision-" + "HISTORY-15".encode().hex()
                row = f"#row-{target}"
                page.run(f"document.querySelector('{row}').scrollIntoView({{block: 'center'}})")
                page.click(row)
                before = page.top_of(row) - page.top_of(f"#{heading}")
                self.assertLess(before, 300)

                state["decisions"].insert(0, dict(original, id="HISTORY-NEW", question="New history decision?"))
                self.republish(page, state)
                self.assertIn("New history decision?", page.text())
                self.assertEqual(page.selected_decision(), target)
                self.assertAlmostEqual(page.top_of(row) - page.top_of(f"#{heading}"), before, delta=1)

    def test_desktop_page_stays_put_when_a_card_moves_to_another_lane(self):
        self.long_state()
        page = self.open_page(DESKTOP)
        page.click("#work-tab")
        page.run("document.scrollingElement.scrollTop = 1500")
        mover = page.run("[...document.querySelectorAll('.collapsible.planned .work')].find(card => card.getBoundingClientRect().bottom > 0).id")
        watched = page.run("[...document.querySelectorAll('.collapsible.in-review .work')].find(card => card.getBoundingClientRect().top > 0).id")
        before = page.top_of("#" + watched)
        identity = bytes.fromhex(mover.removeprefix("work-card-")).decode()
        landed = {"state": "landed", "layers": [{"id": f"{identity}-L1", "branch": "landed", "status": "merged", "url": "https://example.test/pull/9"}]}
        self.republish(page, self.changed(lambda state: self.work(state, identity).update(landed)))
        self.assertIn("finished", page.run(f"document.getElementById({json.dumps(mover)}).closest('.collapsible').className"))
        self.assertAlmostEqual(page.top_of("#" + watched), before, delta=1)


class PrivateInboxTests(CommandCenterCase):
    def test_icons_follow_project_and_model_without_remote_image_requests(self):
        media = Path(site.name) / "media"
        media.mkdir(exist_ok=True)
        (media / "0123456789abcdef.png").write_bytes(tiny_png(125))
        page = self.open_page(DESKTOP, """
          window.fetch=async()=>({ok:true,json:async()=>[
            {name:'atlas',title:'Atlas',logo:'0123456789abcdef.png',decisions:[],
              work:['claude-sonnet-4','gpt-6.3-astra','gemini-3','unknown'].map((model,i)=>({
                id:String(i),title:'Map '+i,state:'building',activity:{agent:'Agent '+i,state:'running',model}}))},
            {name:'reader',title:'Photo Reader',logo:'https://invalid.example/icon.png',work:[],decisions:[]}]})
        """)
        self.assertEqual(page.run("document.querySelector('#projects .project-icon img')?.getAttribute('src')"), '/media/0123456789abcdef.png')
        self.assertEqual(page.run("""const logo=document.querySelector('#projects .project-icon img')
            logo.decode().then(()=>logo.naturalWidth)"""), 1)
        self.assertEqual(page.run("document.querySelector('#projects a:last-of-type .project-icon').dataset.initials"), 'PR')
        self.assertFalse(page.run("!!document.querySelector('img[src^=http]')"))
        page.click('#views a[href="#work"]')
        for zone in ('.outcome', '.observations'):
            self.assertEqual(page.run(f"[...document.querySelectorAll('{zone} .model-icon')].map(n=>n.dataset.model).sort()"), ['claude','codex','gemini'])
        page.click('#views a[href="#topology"]')
        self.assertEqual(page.run("document.querySelectorAll('.graph-node .project-icon').length"), 4)
        self.assertEqual(page.run("document.querySelectorAll('.graph-node .model-icon').length"), 3)

    def test_running_expires_by_project_and_old_completions_do_not_flood_activity(self):
        page = self.open_page(DESKTOP, """
          const now=Date.now()/1000
          window.projects=['a','b'].map(name=>({name,title:name,synced:now,decisions:[],work:[
            {id:'live',title:'Latest',state:'building',activity:{agent:'Agent 1',state:'running',at:new Date().toISOString()}},
            ...Array.from({length:201},(_,i)=>({id:String(i),title:'Past',state:'done',activity:{agent:'Agent 1'}}))]}))
          window.fetch=async()=>({ok:true,json:async()=>structuredClone(projects)})
        """)
        page.click('#views a[href="#work"]')
        self.assertIn('Latest', page.run("inspector.innerText"))
        self.assertNotIn('Past', page.run("inspector.innerText"))
        count = "document.querySelector('[data-metric=running] b').textContent"
        self.assertEqual(page.run(count), '2')
        page.run("projects[0].synced-=600;Coordinator.load()")
        self.assertEqual(page.run(count), '1')
        page.run("projects[0].synced+=600;Coordinator.load()")
        self.assertEqual(page.run(count), '2')
        page.run("projects[0].work[0].state='done';Coordinator.load()")
        self.assertIn('Agent 1 · Completed', page.run("inspector.innerText"))
        page.run("projects[1].work[0].state='landed';Coordinator.load()")
        self.assertIn('Agent 1 · Merged', page.run("inspector.innerText"))
        self.assertIn('Agent 1 · Completed', page.run("inspector.innerText"))

    def test_agent_filter_survives_renumbering(self):
        page = self.open_page(DESKTOP, """
          window.rows=[{id:'A',title:'Maps',state:'building',activity:{agent:'Agent 1',alias:'original',state:'running'}}]
          window.fetch=async()=>({ok:true,json:async()=>[{name:'a',title:'Atlas',decisions:[],work:structuredClone(rows)}]})
        """)
        page.click('#views a[href="#work"]')
        page.run("const picker=document.querySelector('.agent-picker');picker.selectedIndex=1;picker.dispatchEvent(new Event('change',{bubbles:true}))")
        page.run("""rows[0].activity.agent='Agent 2'
            rows.unshift({id:'B',title:'Other',state:'building',activity:{agent:'Agent 1',alias:'new',state:'idle'}})
            Coordinator.load()""")
        self.assertIn('Agent 2 · running', page.run("inspector.innerText"))
        self.assertNotIn('Other', page.run("inspector.innerText + document.querySelector('.outcome').innerText"))
        page.run("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'/',bubbles:true}))")
        self.assertEqual(page.run("location.hash"), "#search")

    def test_inbox_triage_priority_snooze_and_receipts(self):
        page = self.open_page(DESKTOP, """
          window.clock=Date.now()
          Date.now=()=>window.clock
          const choices=[{label:'Go',effect:'Proceed',reversible:true},{label:'Wait',effect:'Pause'}]
          const decisions=['Other','Blocking','Urgent'].map((question,i)=>({
            id:String(i),key:String(i),question,options:choices,
            blocks:i===1?[{id:'next',phase:'start'}]:[],dueAt:i===2?'2025-04-01T10:00:00Z':undefined}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions,
            work:[{id:'w',title:'Release',state:'landed'},{id:'next',title:'Next',state:'planned'}],
            history:[{date:'2025-01-01',question:'Ship?',answer:'Yes',applied:true,blocks:[{id:'w'}]}]}]})
        """)
        self.assertEqual(page.run("[...document.querySelectorAll('[data-queue]')].map(b=>b.innerText)"),
                         ['All', 'Needs you', 'Finished', 'In progress', 'Applied'])
        page.click('[data-queue="To decide"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.message h3')].map(h=>h.textContent)"),['Urgent','Blocking','Other'])
        page.click('.message')
        page.run("document.dispatchEvent(new KeyboardEvent('keydown',{key:'2',bubbles:true}))")
        self.assertTrue(page.run("document.querySelectorAll('.choice input')[1].checked"))
        page.run("const s=document.querySelector('.snooze');s.value='60';s.dispatchEvent(new Event('change',{bubbles:true}))")
        self.assertIn('Later · 1',page.text())
        page.run("window.clock+=3600001;window.dispatchEvent(new Event('focus'))")
        self.assertNotIn('Later · 1',page.text())
        page.click('[data-queue="Handled"]')
        self.assertEqual(page.run("document.querySelector('#content h2').innerText"), 'Applied decisions')
        self.assertIn('Ship?',page.text())
        self.assertIn('Release',page.text())

    def test_history_identifies_scrapped_work(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],
            work:[{id:'w',title:'Card',state:'scrapped'}],
            history:[{date:'2025-01-01',question:'Keep it?',answer:'Scrap',applied:true,blocks:[{id:'w'}]}]}]})
        """)
        page.click('[aria-label="History"]')
        self.assertEqual(page.run("document.querySelector('.decision-result strong').innerText"), 'Card · Scrapped')

    def test_all_projects_and_inbox_filters_fit_or_scroll_on_phones(self):
        page = self.recommendation_page()
        for width in (320, 371, 1440):
            page.set_viewport((width, 640))
            self.assertTrue(page.run("""
              document.fonts.ready.then(()=>{
                const name=document.querySelector('#scope .name')
                const row=document.querySelector('.triage')
                row.scrollLeft=row.scrollWidth
                return name.innerText==='All projects' && name.scrollWidth<=name.clientWidth &&
                  row.lastElementChild.getBoundingClientRect().right<=document.documentElement.clientWidth &&
                  row.scrollHeight===row.clientHeight && document.body.scrollWidth<=innerWidth
              })
            """), width)

    def test_long_project_name_keeps_the_app_bar_on_one_line(self):
        page = self.open_page((371, 760), """
          window.fetch=async()=>({ok:true,json:async()=>['one','two'].map(name=>({name,decisions:[],work:[],
            title:'Reader 1.3.0 design implementation',thread:'t3-thread://v2/env/chief'}))})
        """)
        page.run("location.hash='#work?project=one'")
        for width in (371, 320):
            page.set_viewport((width, 760))
            self.assertLessEqual(page.run("document.querySelector('header').offsetHeight"), 60)
            self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
            self.assertTrue(page.run("""[...document.querySelectorAll('#scope>button,#tools button,#tools a')]
              .every(e=>{const r=e.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth && r.height>=44 && r.height<=60})"""))
        self.assertEqual(page.run("document.querySelector('#tools .thread-link').getAttribute('aria-label')"), 'Coordinator in T3')

    def test_work_names_what_holds_an_item_instead_of_its_stage(self):
        page = self.open_page((371, 760), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work:[
            {id:'a',title:'Keys',state:'building',blocked:'No device'},
            {id:'b',title:'Sync',state:'building',blockedBy:['a']},
            {id:'c',title:'Map',state:'in-review'}]}]})
        """)
        page.click('#views a[href="#work"]')
        self.assertEqual(page.run("""Object.fromEntries([...document.querySelectorAll('.outcome')]
          .map(o=>[o.querySelector('h3').innerText,o.querySelector('.state').innerText]))"""),
                         {'Keys': 'Blocked', 'Sync': 'Waiting', 'Map': 'In review'})

    def test_long_next_step_opens_from_two_lines(self):
        page = self.open_page((371, 760), """
          window.EventSource=class {constructor(){window.stream=this} close(){}}
          window.next='The faster tests go in first, then remote sync. '.repeat(6)
          window.fetch=async()=>({ok:true,json:async()=>[
            {name:'one',title:'Atlas',decisions:[],work:[],next},
            {name:'two',title:'Short',decisions:[],work:[],next:'Ship it.'}]})
        """)
        until = "new Promise((ok,no)=>{const t=Date.now();(function f(){%s?ok():Date.now()-t>3000?no(Error('timeout')):setTimeout(f,20)})()})"
        page.run("location.hash='#progress?project=one'")
        page.run(until % "document.querySelector('.next button')")
        height = "document.querySelector('.next p').clientHeight"
        closed = page.run(height)
        page.click('.next button')
        page.run(until % "document.querySelector('.next button').getAttribute('aria-expanded')==='true'")
        self.assertGreater(page.run(height), closed * 2)
        page.run("next='Another long plan for the week. '.repeat(12);stream.onmessage()")
        page.run(until % "document.querySelector('.next button')?.getAttribute('aria-expanded')==='false'")
        page.run("location.hash='#progress?project=two'")
        page.run(until % "document.querySelector('.next p')?.textContent==='Ship it.'")
        self.assertFalse(page.run("!!document.querySelector('.next button')"))

    def test_work_keeps_answered_gates_until_they_resolve(self):
        page = self.open_page((371, 760), """
          const answer=(sent)=>[{action:'answer',text:'Yes',sent}]
          const gate=(id,work,extra)=>({id,key:id,question:'Question '+id,blocks:[{id:work,phase:'landing'}],...extra})
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',
            work:['A','B','C'].map(id=>({id,title:'Task '+id,state:'ready',held:true})),
            decisions:[gate('1','A',{escalation:'t',replies:answer(true)}),gate('2','B',{replies:answer(false)}),
              gate('3','C'),gate('4','C')]}]})
        """)
        self.assertEqual(page.run("document.querySelector('#views .badge').firstChild.textContent"), '3')
        page.click('#views a[href="#work"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.gate')].map(a=>a.innerText)"),
                         ['Confirm in T3 before merging', 'Saved · waiting for delivery',
                          'Decide before merging · Question 3', 'Decide before merging · Question 4'])
        self.assertEqual(page.run("[...document.querySelectorAll('.outcome .state')].map(s=>s.innerText)"),
                         ['Needs you', 'On hold', 'Needs you'])

    def test_rows_show_every_hold_and_mark_stale_activity(self):
        page = self.open_page((371, 760), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work:[
            {id:'a',title:'Keys',state:'building',active:false},
            {id:'b',title:'Sync',state:'building',blocked:'No device',blockedBy:['a'],
              activity:{agent:'claude-opus',state:'running',approvals:2,stale:true}}]}]})
        """)
        page.click('#views a[href="#work"]')
        row = page.run("[...document.querySelectorAll('.outcome')].find(o=>o.innerText.includes('Sync')).innerText")
        for text in ('No device', 'Waiting for Keys', 'Pending approvals at last update · 2', 'claude-opus · was running'):
            self.assertIn(text, row)
        page.run("location.hash='#progress?project=one'")
        page.run("new Promise(done=>setTimeout(done,200))")
        self.assertEqual(page.run("[...document.querySelectorAll('.fold')].map(o=>o.innerText.split('\\n').filter(Boolean))"),
                         [['Sync', 'No device', 'Waiting for Keys', 'Blocked'], ['Keys', 'Waiting']])

    def test_open_work_row_still_receives_updates(self):
        page = self.open_page((371, 760), """
          window.EventSource=class {constructor(){window.stream=this} close(){}}
          window.activity={agent:'Agent 1',state:'running'}
          window.fetch=async()=>({ok:true,json:async()=>[{name:'a',title:'Atlas',decisions:[],
            work:[{id:'A',title:'A',state:'building',activity:{...activity}}]}]})
        """)
        page.click('#views a[href="#work"]')
        page.click('.fold summary')
        page.run("activity.approvals=1;stream.onmessage();new Promise(done=>setTimeout(done,200))")
        self.assertIn('Pending approvals · 1', page.text())
        self.assertTrue(page.run("document.querySelector('.fold').open"))

    def test_focus_rings_and_graph_controls_stay_visible(self):
        page = self.open_page((320, 720), """
          const work=Array.from({length:40},(_,i)=>({id:String(i),title:'Task '+i,state:'building'}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',work,
            decisions:[{id:'1',key:'1',question:'Ship?'}]}]})
        """)
        page.send('Input.dispatchKeyEvent', type='rawKeyDown', key='Tab', code='Tab', windowsVirtualKeyCode=9)
        offset = "(e=>{e.focus();return [e.matches(':focus-visible'),parseFloat(getComputedStyle(e).outlineOffset)<0]})"
        self.assertEqual(page.run(offset + "(document.querySelector('.message'))"), [True, True])
        page.click('#views a[href="#topology"]')
        page.click('[aria-label="Fit map to screen"]')
        self.assertTrue(page.run("""document.querySelector('.graph-window').getBoundingClientRect().bottom
          <=document.querySelector('.graph-zoom').getBoundingClientRect().top"""))

    def test_long_gates_wrap_and_keep_separate_touch_areas(self):
        page = self.open_page((320, 720), """
          const gate=id=>({id,key:id,question:'Ship LibrarySyncCoordinatorIntegrationTests'+id+'.swift?',
            blocks:[{id:'a',phase:'landing'}],dueAt:new Date(Date.now()+90*3600e3).toISOString()})
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[gate('Alpha'),gate('Beta')],
            work:[{id:'a',title:'Keys',state:'ready',held:true}]}]})
        """)
        page.send('Emulation.setTouchEmulationEnabled', enabled=True)
        page.click('#views a[href="#work"]')
        self.assertEqual(page.run("""(()=>{const list=document.querySelector('.list').getBoundingClientRect()
          const [a,b]=[...document.querySelectorAll('.gate')].map(g=>g.getBoundingClientRect())
          return [a.right<=list.right,b.right<=list.right,a.bottom<=b.top]})()"""), [True, True, True])
        page.click('.gate')
        page.run("new Promise(done=>setTimeout(done,100))")
        self.assertRegex(page.run("document.querySelector('.due').textContent"), r'\d:\d\d')

    def test_reverse_tab_stops_below_the_sticky_bar(self):
        for size, bar in (((320, 650), '#views'), (DESKTOP, '#metrics')):
            with self.subTest(size=size):
                page = self.open_page(size, """
                  const work=Array.from({length:15},(_,i)=>({id:String(i),title:'Task '+i,state:'ready',held:true}))
                  window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',work,
                    decisions:work.map(w=>({id:w.id,key:w.id,question:'Q'+w.id,blocks:[{id:w.id,phase:'landing'}]}))}]})
                """)
                page.click('#views a[href="#work"]')
                page.run("[...document.querySelectorAll('.gate')].at(-1).focus()")
                for _ in range(20):
                    page.send('Input.dispatchKeyEvent', type='rawKeyDown', key='Tab', code='Tab', windowsVirtualKeyCode=9, modifiers=8)
                    page.send('Input.dispatchKeyEvent', type='keyUp', key='Tab', code='Tab', windowsVirtualKeyCode=9, modifiers=8)
                    self.assertGreaterEqual(page.run(f"""document.activeElement.getBoundingClientRect().top
                      -document.querySelector('{bar}').getBoundingClientRect().bottom"""), 0)

    def test_project_name_stays_readable_across_the_phone_breakpoint(self):
        page = self.open_page((621, 760), """
          window.fetch=async()=>({ok:true,json:async()=>['one','two'].map(name=>({name,
            title:'Reader design implementation '+name,thread:'t3-thread://v2/env/'+name,decisions:[],work:[]}))})
        """)
        page.run("location.hash='#work?project=one'")
        for width in (620, 621, 640, 740, 741, 820):
            page.set_viewport((width, 760))
            page.run("new Promise(done=>setTimeout(done,60))")
            self.assertGreater(page.run("document.querySelector('#scope .name').clientWidth"), 90, width)

    def test_working_excludes_held_and_blocked_work(self):
        page = self.open_page(DESKTOP, """
          const work=[{active:true},{held:true},{blocked:'Missing input'},{active:false}].map((flags,i)=>
            ({id:String(i),title:'Task '+i,state:'building',...flags}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work}]})
        """)
        page.click('[data-queue="Working"]')
        self.assertEqual(page.run("[...document.querySelectorAll('#content .resource')].map(a=>a.textContent)"),
                         ['Atlas · Task 0'])

    def test_return_to_filtered_inbox(self):
        page = self.recommendation_page()
        page.click('[data-queue="To decide"]')
        page.click('.message')
        page.click('.back')
        self.assertEqual(page.run("document.querySelector('[data-queue][aria-pressed=true]').textContent"), 'Needs you')

    def test_thread_links_and_observed_lineage(self):
        page = self.open_page(DESKTOP, """
          const work=['Parent','Child','Other'].map((title,i)=>({title,id:String(i),state:'building',
            activity:{agent:title,alias:title,parentAlias:i===1?'Parent':undefined,
              thread:i===2?'javascript:bad':'t3-thread://v2/env/'+i}}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work}]})
        """)
        page.click('#views a[href="#topology"]')
        page.click('[aria-label="Group by agent"]')
        self.assertTrue(page.run("""const x=name=>[...document.querySelectorAll('.graph-group')]
          .find(g=>g.innerText===name).offsetLeft
          x('Child')>x('Parent') && x('Other')===x('Parent')"""))
        page.click('.graph-node[data-work="1"]')
        self.assertEqual(page.run("document.querySelector('#inspector .thread-link').getAttribute('href')"),'https://app.t3.codes/threads/env/1')
        page.click('.graph-node[data-work="2"]')
        self.assertFalse(page.run("!!document.querySelector('#inspector .thread-link')"))

    def test_thread_links_preserve_delegated_ids_and_reject_invalid_routes(self):
        page = self.open_page(DESKTOP, """
          const links = ['[Owner](t3-thread://v2/env/thread:task/a%253Ab?view=1#extra)',
            'https://app.t3.codes/threads/env/thread%3Atask%2Fa%253Ab#extra',
            'https://other.example/threads/env/task', 't3-thread://v2/env/%2e%2e',
            't3-thread://v2/../task', 't3-thread://v2/env/']
          const work=links.map((thread,i)=>({id:String(i),title:'Task '+i,state:'building',activity:{thread}}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work}]})
        """)
        page.click('#views a[href="#topology"]')
        for i in range(6):
            page.click(f'.graph-node[data-work="{i}"]')
            href=page.run("document.querySelector('#inspector .thread-link')?.href")
            self.assertEqual(href, 'https://app.t3.codes/threads/env/thread%3Atask%2Fa%253Ab' if i<2 else None)

    def test_graph_without_iterator_helpers_keeps_compact_work(self):
        page = self.open_page(DESKTOP, """
          delete Iterator.prototype.map
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work:[
            {id:'A',title:'Cache',state:'building'},{id:'B',title:'Map',state:'planned',blockedBy:['A']}]}]})
        """)
        page.click('#views a[href="#topology"]')
        self.assertEqual(page.run("document.querySelectorAll('.diagram .node').length"), 2)

    def test_graph_switches_to_agent_tree_and_zooms_with_wheel(self):
        page = self.open_page(DESKTOP, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],work:[
            {id:'A',title:'Cache',state:'building',activity:{agent:'Agent 1',model:'claude'}},
            {id:'B',title:'Map',state:'planned',activity:{agent:'Agent 1'},blockedBy:['A']},
            {id:'C',title:'Search',state:'planned'}]}]})
        """)
        page.click('#views a[href="#topology"]')
        page.click('.graph-node[data-work="B"]')
        page.run("""document.querySelector('.graph-window').dispatchEvent(
            new WheelEvent('wheel',{deltaY:-160,clientX:560,clientY:480,bubbles:true,cancelable:true}))
            document.querySelector('[aria-label="Group by agent"]').click()
            new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))""")
        self.assertEqual(page.run("document.querySelector('.graph-scale').textContent"),
                         page.run("Math.round(100*document.querySelector('.graph-window').__zoom.k)+'%'"))
        self.assertEqual(page.run("document.querySelectorAll('.graph-group').length"), 3)
        self.assertIn("Unassigned", page.text())
        self.assertEqual(page.run("document.querySelectorAll('.graph-node').length"), 3)
        self.assertEqual(page.run("document.querySelector('.graph-node[aria-pressed=true]').dataset.work"), "B")
        start = page.run("document.querySelector('.graph-scale').textContent")
        page.run("""document.querySelector('.graph-window').dispatchEvent(
            new WheelEvent('wheel',{deltaY:-160,clientX:560,clientY:480,bubbles:true,cancelable:true}))
            new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))""")
        self.assertNotEqual(page.run("document.querySelector('.graph-scale').textContent"), start)
        page.click('[aria-label="Fit map to screen"]')
        self.assertEqual(page.run("document.querySelector('.graph-scale').textContent"), start)
        page.click('[aria-label="Show dependencies"]')
        self.assertEqual(page.run("document.querySelectorAll('.graph-edge').length"), 1)
        self.assertEqual(page.run("pageErrors"), [])

    def test_dependency_routes_clear_all_unrelated_cards(self):
        page = self.open_page((1080,800), """
          const work=[[],[],['A','B'],['A'],['A','B','D']].map((blockedBy,i)=>
            ({id:'ABCDE'[i],title:'ABCDE'[i],state:'planned',blockedBy}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'One',decisions:[],work}]})
        """)
        page.click('#views a[href="#topology"]')
        self.assert_clear_routes(page)

    def test_parallel_stack_and_provisional_routes_clear_cards(self):
        page = self.open_page((1080,800), """
          const work=[[],[],[],['0','2'],['0','1']].map((provisionalOn,i)=>({
            id:String(i), title:String(i), state:'planned', provisionalOn,
            layers:[{id:'L'+i, stackedOn:i>=3?'L0':undefined}]}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'One',decisions:[],work}]})
        """)
        page.click('#views a[href="#topology"]')
        self.assert_clear_routes(page)

    def assert_clear_routes(self, page):
        self.assertEqual(page.run("document.querySelectorAll('.graph-edge').length"), 6)
        self.assertTrue(page.run("""
          const cards=[...document.querySelectorAll('.graph-node')]
          const edges=[...document.querySelectorAll('.graph-edge')]
          edges.every(edge=>Array.from({length:201},(_,i)=>edge.getPointAtLength(edge.getTotalLength()*i/200))
            .every(p=>cards.every(c=>p.x<=c.offsetLeft+1 || p.x>=c.offsetLeft+c.offsetWidth-1 ||
              p.y<=c.offsetTop+1 || p.y>=c.offsetTop+c.offsetHeight-1)))"""))

    def test_long_edges_leave_the_middle_column_clear(self):
        page = self.open_page((1080,800), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'One',decisions:[],work:[
            {id:'A',title:'Source',state:'building'},
            {id:'B',title:'Middle',state:'planned',blockedBy:['A']},
            {id:'D',title:'Other',state:'planned',blockedBy:['A']},
            {id:'C',title:'End',state:'planned',blockedBy:['A','B']}]}]})
        """)
        page.click('#views a[href="#topology"]')
        self.assertTrue(page.run("""const edge=document.querySelectorAll('.graph-edge')[2]
          const card=document.querySelector('.graph-node[data-work="B"]')
          Array.from({length:101},(_,i)=>edge.getPointAtLength(edge.getTotalLength()*i/100))
            .every(p=>p.x<card.offsetLeft || p.x>card.offsetLeft+card.offsetWidth || p.y<card.offsetTop || p.y>card.offsetTop+card.offsetHeight)"""))

    def test_desktop_graph_uses_project_local_edges_and_selection(self):
        page = self.open_page(DESKTOP, """
          window.fetch=async()=>({ok:true,json:async()=>[
            {name:'one',title:'One',decisions:[],work:[
              {id:'A',title:'Library',state:'building',activity:{agent:'Agent 1'},layers:[{id:'base',status:'open'}]},
              {id:'B',title:'Reader',state:'planned',activity:{agent:'Agent 1'},blockedBy:['A'],layers:[
                {id:'next',status:'open',stackedOn:'base',url:'https://github.com/org/repo/pull/2'}]},
              {id:'C',title:'Preview',state:'building',provisionalOn:['A']}]},
            {name:'two',title:'Two',decisions:[],work:[
              {id:'A',title:'Other',state:'building',activity:{agent:'Agent 1'},blockedBy:['B']},
              {id:'B',title:'Cycle',state:'building',blockedBy:['A']}]}]})
        """)
        page.click('#views a[href="#topology"]')
        self.assertEqual(page.run("document.querySelectorAll('.graph-node').length"), 5)
        self.assertEqual(page.run("document.querySelectorAll('.graph-edge').length"), 5)
        page.click('.graph-node[data-work="B"]')
        details = page.run("document.querySelector('#inspector').innerText")
        for label in ("Reader", "Waiting for Library", "Stacked on base", "More from Agent 1"):
            self.assertIn(label, details)
        self.assertNotIn("Other", details)
        self.assertEqual(page.run("document.querySelector('#inspector .resource').href"), "https://github.com/org/repo/pull/2/files")
        page.click('#inspector .relation')
        self.assertEqual(page.run("document.activeElement.dataset.work"), "A")
        page.run("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))")
        self.assertEqual(page.run("document.activeElement.dataset.work"), "B")
        page.run("Coordinator.load(true)")
        self.assertEqual(page.run("document.activeElement.dataset.work"), "B")
        start = page.run("document.querySelector('.graph-scale').textContent")
        page.click('[aria-label="Zoom in"]')
        self.assertNotEqual(page.run("document.querySelector('.graph-scale').textContent"), start)
        page.click('[aria-label="Fit map to screen"]')
        self.assertEqual(page.run("document.querySelector('.graph-scale').textContent"), start)
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))


    def review_workspace_page(self, size):
        return self.open_page(size, r"""
          window.sent=[]
          window.board=[{name:'app',title:'Photos',decisions:[],work:[
            {id:'A',key:'a1',title:'Sync',state:'in-review',diff:'@@ tile @@\n-old\n+<b>new</b>'},
            {id:'B',key:'b1',title:'Export',state:'landed',results:[{url:'<https://example.org/demo>'}]}]}]
          window.fetch=async(path,request)=>{
            if (path==='/reply') {
              const payload=JSON.parse(request.body)
              window.sent.push(payload)
              if(payload.action==='seen') board[0].work[1].seen=true
            }
            return {ok:true,json:async()=>structuredClone(board)}
          }
        """)

    def test_review_refresh_cannot_replace_an_unseen_version_or_advance_on_removal(self):
        page = self.review_workspace_page((1320,860))
        page.click('#views a[href="#reviews"]')
        page.click('.review-queue button:nth-child(2)')
        page.run("board[0].work[1].key='b2';board[0].work[1].diff='+replacement';Coordinator.load()")
        self.assertNotIn('+replacement', page.run("document.querySelector('.review-sheet').textContent"))
        self.assertFalse(page.run("!!document.querySelector('.review-mark')"))
        page.click('.refresh-review')
        self.assertIn('+replacement', page.run("document.querySelector('.review-sheet').textContent"))
        self.assertTrue(page.run("!!document.querySelector('.review-mark')"))
        page.run("board[0].work.pop();Coordinator.load()")
        self.assertIn('Export', page.run("document.querySelector('.review-sheet h3').innerText"))
        self.assertFalse(page.run("!!document.querySelector('.review-mark')"))
        page.click('.refresh-review')
        self.assertIn('Sync', page.run("document.querySelector('.review-sheet h3').innerText"))
        self.assertEqual(page.run('window.sent'), [])

    def test_changed_review_keeps_feedback_copyable(self):
        page = self.review_workspace_page((1320,860))
        page.click('#views a[href="#reviews"]')
        page.click('#inspector .feedback summary')
        page.run("""const field=document.querySelector('#inspector textarea')
          field.value='Fix retry';field.dispatchEvent(new Event('input',{bubbles:true}))
          board[0].work[0].key='a2';Coordinator.load()""")
        self.assertEqual(page.run("document.querySelector('#inspector textarea')?.value || ''"), 'Fix retry')
        self.assertFalse(page.run("!!document.querySelector('#inspector .composer button:not(:disabled)')"))
        page.click('.refresh-review')
        self.assertFalse(page.run("!!document.querySelector('#inspector textarea')?.value"))
        self.assertEqual(page.run('sent'), [])

    def test_visual_review_pairs_media_and_routes_approval(self):
        page = self.review_workspace_page((1320,860))
        page.run("""Object.assign(board[0].work[0],{
          media:[{file:'new.png',caption:'02-after'},{file:'old.png',caption:'01-before'},{file:'demo.mp4'}],
          activity:{thread:'t3-thread://v2/env/worker'},results:[{label:'Interactive preview',url:'https://example.org/try'}]})
          board[0].decisions=[{id:'d',key:'d1',question:'Accept?',blocks:[{id:'A',phase:'acceptance'}]}]
          Coordinator.load()""")
        page.click('#views a[href="#reviews"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.comparison img')].map(i=>i.alt)"),['01-before','02-after'])
        self.assertTrue(page.run("!!document.querySelector('video[controls]')"))
        self.assertEqual(page.run("document.querySelector('.preview-link').href"), 'https://example.org/try')
        self.assertNotIn('+<b>new</b>',page.text())
        self.assertIn('Request changes',page.text())
        self.assertIn('Open in T3',page.text())
        page.click('.approve')
        self.assertIn('Accept?',page.text())
        self.assertEqual(page.run('window.sent'), [])

    def test_review_workspace_selects_a_change_and_keeps_actions_scoped(self):
        page = self.review_workspace_page((1320,860))
        page.click('#views a[href="#reviews"]')
        self.assertNotIn('+<b>new</b>', page.text())
        page.click('.patch summary')
        self.assertIn('+<b>new</b>', page.text())
        self.assertFalse(page.run("!!document.querySelector('.patch pre b,.review-mark')"))
        page.click('#inspector .feedback summary')
        page.run("""const draft=document.querySelector('#inspector textarea')
                    draft.value='Check retries';draft.dispatchEvent(new Event('input',{bubbles:true}))""")
        page.click('.review-queue button:nth-child(2)')
        self.assertIn('Export', page.run("document.querySelector('.review-sheet h3').innerText"))
        self.assertEqual(page.run("document.querySelector('.review-sheet .resource').href"), 'https://example.org/demo')
        page.run("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'k',bubbles:true}))")
        self.assertEqual(page.run("document.querySelector('#inspector textarea').value"), 'Check retries')
        page.run("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'j',bubbles:true}))")
        page.click('#inspector .review-mark')
        self.assertEqual(page.run("window.sent"), [dict(name='app',action='seen',keys=['b1'],text='')])
        self.assertIn('Sync', page.run("document.querySelector('.review-sheet h3').innerText"))

    def test_review_phone_steps_are_optional_and_do_not_send_replies(self):
        page = self.review_workspace_page((320,720))
        page.click('#views a[href="#reviews"]')
        self.assertEqual(page.run("document.querySelectorAll('.outcome').length"), 2)
        page.click('.review-focus')
        page.click('.review-steps [aria-label="Next change"]')
        self.assertIn('Export', page.run("document.querySelector('.review-sheet h3').innerText"))
        page.run("""const sheet=document.querySelector('.review-sheet')
                    for(const [type,x] of [['touchstart',55],['touchend',215]]){
                      const finger=new Touch({identifier:1,target:sheet,clientX:x,clientY:140})
                      sheet.dispatchEvent(new TouchEvent(type,{bubbles:true,touches:type==='touchstart'?[finger]:[],changedTouches:[finger]}))
                    }""")
        self.assertIn('Sync', page.run("document.querySelector('.review-sheet h3').innerText"))
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
        self.assertEqual(page.run("window.sent"), [])
        page.click('.review-focus')
        self.assertEqual(page.run("document.querySelectorAll('.outcome').length"), 2)


    def pile_page(self, size):
        media = Path(site.name) / "media"
        media.mkdir(exist_ok=True)
        for index in range(1, 5):
            (media / f"shot{index}.png").write_bytes(tiny_png(60 * index))
        return self.open_page(size, r"""
          const ago=days=>new Date(Date.now()-days*86400000).toISOString()
          window.sent=[]
          window.board=[{name:'app',title:'Photos',decisions:[],work:[
            {id:'T1',key:'t1',title:'Older try',state:'shown',stateAt:ago(3),description:'First idea',media:[{file:'shot1.png',caption:'Grid'}]},
            {id:'T2',key:'t2',title:'Newer try',state:'shown',stateAt:ago(1),description:'Second idea',
              media:[{file:'shot3.png',caption:'After'},{file:'shot2.png',caption:'Before'}],
              results:[{label:'Preview',url:'https://example.org/try'}]},
            {id:'C',key:'c',title:'Closed change',state:'in-review',layers:[{id:'L',status:'closed'}]},
            {id:'B1',key:'b1',title:'Build 1',state:'done',checkedAt:ago(3),coveredBy:'B2'},
            {id:'B2',key:'b2',title:'Build 2',state:'done',checkedAt:ago(2),coveredBy:'B3'},
            {id:'B3',key:'b3',title:'Build 3',state:'done',checkedAt:ago(1),coveredBy:'B4',media:[{file:'shot4.png'}]},
            {id:'B4',key:'b4',title:'Build 4',state:'building'},
            {id:'O',key:'o',title:'Old fix',state:'landed',checkedAt:ago(20)},
            {id:'P',key:'p',title:'Older fix',state:'landed',checkedAt:ago(30)}]}]
          window.fetch=async(path,request)=>{
            if(path==='/reply'){
              const payload=JSON.parse(request.body);sent.push(payload)
              for(const w of board[0].work) if(payload.keys.includes(w.key)) w.seen=true
            }
            return {ok:true,json:async()=>structuredClone(board)}
          }
        """)

    def settle(self, page, condition):
        self.assertTrue(page.run(f"""new Promise(resolve=>{{const end=Date.now()+4000
          const check=()=>({condition})?resolve(true):Date.now()>end?resolve(false):setTimeout(check,20);check()}})"""), condition)

    def test_reviews_put_newest_first_and_fold_replaced_and_old_work(self):
        page = self.pile_page(PHONE)
        page.click('#views a[href="#reviews"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.outcome>h3')].map(h=>h.textContent)"),
                         ['Newer try', 'Older try', 'Build 3'], 'Build 4 is unfinished, so Build 3 still leads')
        self.assertEqual(page.run("[...document.querySelectorAll('.covers h3')].map(h=>h.textContent)"), ['Build 2', 'Build 1'])
        self.assertEqual(page.run("[...document.querySelectorAll('.earlier h3')].map(h=>h.textContent)"), ['Old fix', 'Older fix'])
        self.assertIn('3', page.run("document.querySelector('#views a[href=\"#reviews\"]').textContent"))
        page.click('.review-mark')
        self.assertEqual(sorted(page.run("sent.at(-1).keys")), ['b1', 'b2', 'b3'])
        self.assertEqual(page.run("[...document.querySelectorAll('.earlier .review-mark')].length"), 2, 'Each old result has its own action')
        page.click('.earlier .secondary')
        self.assertEqual(sorted(page.run("sent.at(-1).keys")), ['o', 'p'])
        self.assertFalse(page.run("!!document.querySelector('.earlier,.covers')"))
        page.run("Object.assign(board[0].work[6],{state:'done',checkedAt:new Date().toISOString()});Coordinator.load()")
        self.assertIn('Build 4', page.text())
        page.run("board[0].work[6].seen=true;Object.assign(board[0].work[3],{seen:false,key:'b1-new'});Coordinator.load(true)")
        self.assertIn('Build 1', page.text(), 'New evidence shows even when the user reviewed its cover')

    def test_covered_result_stands_alone_when_its_cover_is_dropped_or_older(self):
        page = self.pile_page(PHONE)
        page.click('#views a[href="#reviews"]')
        page.run("board[0].work[5].state='scrapped';Coordinator.load(true)")
        titles = "[...document.querySelectorAll('.outcome>h3')].map(h=>h.textContent)"
        self.assertEqual(page.run(titles), ['Newer try', 'Older try', 'Build 2'])
        page.run("board[0].work[4].seen=true;board[0].work[3].checkedAt=new Date().toISOString();Coordinator.load(true)")
        self.assertEqual(page.run(titles), ['Newer try', 'Older try', 'Build 1'])

    def test_a_group_changed_since_it_was_shown_cannot_be_marked(self):
        page = self.pile_page((1320, 860))
        page.click('#views a[href="#reviews"]')
        page.click('.review-queue button:nth-child(3)')
        self.assertIn('Mark all 3 as reviewed', page.run("inspector.innerText"))
        page.run("board[0].work[3].key='b1-new';Coordinator.load()")
        self.assertTrue(page.run("!!document.querySelector('.refresh-review') && !document.querySelector('#inspector .review-mark')"))
        page.click('.refresh-review')
        page.click('.review-sheet figure button')
        page.run("delete board[0].work[3].coveredBy;Coordinator.load()")
        page.click('dialog [aria-label="Close image"]')
        page.run("Coordinator.load()")
        self.assertTrue(page.run("!!document.querySelector('.refresh-review')"), 'Unfolding also changes the group')
        page.click('.refresh-review')
        self.assertIn('Build 1', page.run("document.querySelector('.review-queue').innerText"))
        self.assertEqual(page.run('sent'), [])

    def test_combined_cards_never_swap_a_version_silently(self):
        page = self.pile_page(PHONE)
        page.run("Object.assign(board[0].work[7],{coveredBy:'P'});Coordinator.load()")
        for route, opener, mark in (('#reviews', None, '.outcome .review-mark'), ('#reviews', '.earlier>summary', '.earlier .review-mark'),
                                    ('#review/' + 'app%2FPhotos', None, '.seen')):
            page.run(f"location.hash='{route}';dispatchEvent(new Event('popstate'))")
            page.run("document.querySelectorAll('.earlier .fold').forEach(d=>d.open=true)")
            if opener:
                page.click(opener)
            row = 7 if opener else 3
            self.assertTrue(page.run(f"!!document.querySelector('{mark}')"))
            page.run(f"board[0].work[{row}].key+='-new';Coordinator.load()")
            page.run("Coordinator.load()")
            self.assertTrue(page.run("!!document.querySelector('.refresh-review')"), route)
            self.assertFalse(page.run(f"!!document.querySelector('{mark}')"), route)
            page.click('.refresh-review')
            self.assertTrue(page.run(f"!!document.querySelector('{mark}')"), route)
            if opener:
                page.click(opener)
        self.assertEqual(page.run("document.querySelector('.seen').innerText"), 'Mark all 3')
        page.click('.seen')
        self.assertEqual(len(page.run("sent.at(-1).keys")), 3)

    def test_older_bulk_review_holds_while_its_cards_are_closed(self):
        page = self.pile_page(PHONE)
        page.run("Object.assign(board[0].work[7],{coveredBy:'P'});Coordinator.load()")
        page.click('#views a[href="#reviews"]')
        page.click('.earlier>summary')
        bulk = "document.querySelector('.earlier section>.row button').innerText"
        for opened_first in (False, True):
            page.run(f"document.querySelector('.earlier .fold').open={str(opened_first).lower()}")
            page.run("board[0].work[7].key+='-new';Coordinator.load()")
            page.run("document.querySelector('.earlier .fold').open=false")
            page.run("Coordinator.load()")
            self.assertEqual(page.run(bulk), 'Refresh')
            page.click('.earlier section>.row button')
            self.settle(page, bulk + "==='Mark all 2 as reviewed'")
            self.assertEqual(page.run('sent'), [])
        page.click('.earlier section>.row button')
        self.assertEqual(sorted(page.run("sent.at(-1).keys")), ['o-new-new', 'p'])

    def test_recent_work_never_hides_under_an_old_cover(self):
        page = self.pile_page(PHONE)
        page.run("board[0].work.push({id:'N',key:'n',title:'Late fix',state:'landed',checkedAt:new Date().toISOString(),coveredBy:'O'});Coordinator.load()")
        page.click('#views a[href="#reviews"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.outcome>h3')].map(h=>h.textContent)"),
                         ['Newer try', 'Older try', 'Old fix', 'Build 3'])
        self.assertEqual(page.run("[...document.querySelectorAll('.earlier h3')].map(h=>h.textContent)"), ['Older fix'])

    def test_closing_a_folded_album_returns_to_that_result(self):
        page = self.pile_page(PHONE)
        page.run("""const pair=first=>[{file:first,caption:'One'},{file:'shot4.png',caption:'Two'}]
          board[0].work[1].media=pair('shot1.png');board[0].work[7].media=pair('shot2.png');Coordinator.load()""")
        page.click('#views a[href="#reviews"]')
        page.run("document.querySelectorAll('.earlier,.earlier .fold').forEach(d=>d.open=true)")
        page.click('.earlier figure button')
        page.click('dialog [aria-label="Next image"]')
        page.click('dialog [aria-label="Close image"]')
        self.settle(page, "document.activeElement.closest('.earlier') && document.activeElement.closest('figure').dataset.file==='shot4.png'")

    def test_recordings_open_in_the_viewer_with_details(self):
        page = self.pile_page(PHONE)
        page.run("""board[0].work[1].media=[{file:'shot3.png',caption:'Still'},{file:'walk.mp4',caption:'Walkthrough'}];
          board[0].work[0].media=[];board[0].work[5].media=[];Coordinator.load()""")
        page.send("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
        page.click('#views a[href="#reviews"]')
        page.run("""const inline=document.querySelector('figure video'),canvas=document.createElement('canvas')
          canvas.getContext('2d').fillRect(0,0,9,9);inline.muted=true;inline.srcObject=canvas.captureStream();window.inline=inline;inline.play()""")
        self.assertFalse(page.run("inline.paused"))
        page.click('.recording-open')
        self.assertTrue(page.run("inline.paused"))
        self.assertEqual(page.run("document.querySelector('.viewer-count').textContent"), '2 of 2')
        page.click('dialog [aria-label="Previous image"]')
        self.settle(page, "document.querySelector('.viewer-track').scrollLeft===0")
        self.touch(page, ("touchStart", [(195, 350)]), ("touchEnd", []))
        self.settle(page, "document.querySelector('.viewer').classList.contains('quiet')")
        page.run("document.querySelector('.viewer-track').scrollTo({left:innerWidth,behavior:'instant'})")
        self.settle(page, "document.querySelector('.viewer-count').textContent==='2 of 2'")
        self.assertIn('Walkthrough', page.run("document.querySelector('.viewer-details').innerText"))

    def test_options_sharing_a_picture_keep_their_own_details(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'App',work:[],decisions:[{id:'D',key:'d',question:'Which?',replies:[],
            media:[{file:'same.png',caption:'Now'},{file:'same.png',caption:'Keep'},{file:'same.png',caption:'Swap'}],
            options:['Keep','Swap'].map(label=>({label,effect:label+' it',reversible:true,image:'files/same.png'}))}]}]})
        """)
        page.click('.message')
        for index, label in enumerate(('Keep', 'Swap')):
            page.run(f"document.querySelectorAll('.choice figure button')[{index}].click()")
            text = page.run("document.querySelector('.viewer-details').textContent")
            self.assertIn(label + label, text)
            self.assertIn(label + ' it', text)
            page.click('dialog [aria-label="Close image"]')
            self.settle(page, "!document.querySelector('.viewer')")
        self.assertEqual(page.run("document.querySelectorAll('figure').length"), 3)

    def touch(self, page, *steps):
        for kind, points in steps:
            page.send("Input.dispatchTouchEvent", type=kind,
                      touchPoints=[{"x": x, "y": y, "id": index} for index, (x, y) in enumerate(points)])

    def test_photo_viewer_swipes_across_reviews_with_details(self):
        page = self.pile_page(PHONE)
        page.send("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
        page.click('#views a[href="#reviews"]')
        page.click('.outcome figure button')
        count = "document.querySelector('.viewer-count').textContent"
        details = "document.querySelector('.viewer-details').textContent"
        self.assertEqual(page.run(count), '1 of 4')
        self.assertIn('Newer tryBefore', page.run(details))
        page.click('.viewer-details button')
        self.assertIn('Second idea', page.run("document.querySelector('.viewer-more').innerText"))
        self.assertEqual(page.run("document.querySelector('.viewer-more a').href"), 'https://example.org/try')
        page.click('.viewer-details button')
        for expected in ('2 of 4', '3 of 4'):
            self.touch(page, ("touchStart", [(330, 350)]), *[("touchMove", [(x, 350)]) for x in range(310, 40, -30)], ("touchEnd", []))
            self.settle(page, f"{count}==='{expected}'")
            self.settle(page, "document.querySelector('.viewer-track').scrollLeft%innerWidth===0")
        self.assertIn('Older tryGrid', page.run(details))
        page.run("dispatchEvent(new Event('resize'))")
        page.set_viewport((844, 390))
        self.settle(page, "Math.abs(document.querySelector('.viewer-track').scrollLeft-2*document.querySelector('.viewer-track').clientWidth)<2")
        self.assertEqual(page.run(count), '3 of 4', 'Rotation keeps the picture')
        page.click('dialog [aria-label="Close image"]')
        self.settle(page, "document.activeElement.closest('.outcome')?.querySelector('h3').textContent==='Older try'")
        self.assertEqual(page.run('sent'), [])

    def test_photo_viewer_zooms_pans_and_dismisses_by_touch(self):
        page = self.pile_page(PHONE)
        page.send("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
        page.click('#views a[href="#reviews"]')
        page.click('.outcome figure button')
        page.run("""const style=document.createElement('style');style.textContent='.viewer-photo img{width:100%}'
          document.head.append(style)""")
        zoomed = "!!document.querySelector('.viewer-photo.zoomed')"
        tap = (("touchStart", [(195, 350)]), ("touchEnd", []))
        self.touch(page, *tap, *tap)
        self.settle(page, zoomed)
        left = "document.querySelector('.viewer-photo.zoomed img').getBoundingClientRect().left"
        start = page.run(left)
        self.touch(page, ("touchStart", [(195, 350)]), ("touchMove", [(170, 350)]), ("touchMove", [(145, 350)]), ("touchEnd", []))
        self.assertLess(page.run(left), start)
        self.assertEqual(page.run("document.querySelector('.viewer-count').textContent"), '1 of 4')
        self.touch(page, *tap, *tap)
        self.settle(page, '!' + zoomed)
        self.touch(page, ("touchStart", [(180, 350), (210, 350)]), ("touchMove", [(120, 350), (270, 350)]), ("touchEnd", []))
        self.settle(page, zoomed)
        page.click('dialog [aria-label="Fit image to screen"]')
        self.touch(page, *tap)
        self.settle(page, "document.querySelector('.viewer').classList.contains('quiet')")
        self.touch(page, *tap)
        self.settle(page, "!document.querySelector('.viewer').classList.contains('quiet')")
        self.touch(page, ("touchStart", [(195, 350)]), ("touchMove", [(195, 300)]), ("touchMove", [(195, 220)]), ("touchEnd", []))
        self.settle(page, "!!document.querySelector('.viewer-details.open')")
        for state in ("!document.querySelector('.viewer-details.open')", "!document.querySelector('.viewer')"):
            self.touch(page, ("touchStart", [(195, 200)]), ("touchMove", [(195, 260)]), ("touchMove", [(195, 330)]), ("touchEnd", []))
            self.settle(page, state)

    def test_photo_viewer_arrow_keys_select_the_review_on_desktop(self):
        page = self.pile_page((1320, 860))
        page.click('#views a[href="#reviews"]')
        page.click('.review-sheet figure button')
        self.assertIn('Second idea', page.run("document.querySelector('.viewer-more').innerText"))
        for key in ('ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowLeft'):
            page.run(f"document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{{key:'{key}',bubbles:true}}))")
        self.assertEqual(page.run("document.querySelector('.viewer-count').textContent"), '3 of 4')
        self.settle(page, "document.querySelector('.viewer-track').scrollLeft===2*document.querySelector('.viewer-track').clientWidth")
        self.assertEqual(page.run("document.querySelector('.viewer-count').textContent"), '3 of 4')
        page.click('dialog [aria-label="Close image"]')
        self.settle(page, "document.querySelector('.review-sheet h3').textContent==='Older try'")
        self.assertEqual(page.run('pageErrors'), [])

    def test_stream_refreshes_work_with_one_cost_per_agent(self):
        page = self.open_page(DESKTOP, """
          window.EventSource=class {constructor(url){window.stream=this;this.url=url} close(){}}
          window.activity={agent:'Agent 1',state:'running',model:'Example',costUsd:1.25,durationMs:84000}
          window.fetch=async()=>({ok:true,json:async()=>[{name:'a',title:'Atlas',decisions:[],
            work:['A','B'].map(id=>({id,title:id,state:'building',activity:{...activity}}))}]})
        """)
        page.click('#views a[href="#work"]')
        self.assertEqual(page.run('stream.url'), '/events')
        self.assertEqual(page.run("document.querySelector('[data-metric=cost] b').textContent"), '$1.25')
        self.assertIn('Example', page.text())
        self.assertIn('1m 24s', page.run("inspector.innerText"))
        page.run("activity.costUsd=2;stream.onmessage()")
        self.assertIn('$2.00', page.run("inspector.innerText"))
        self.assertIn('$1.25', page.run("inspector.innerText"))
        page.run("activity.state='idle';delete activity.costUsd;stream.onmessage()")
        self.assertIn('Agent 1 · idle', page.run("document.querySelector('#inspector').innerText"))
        self.assertIn('Unavailable', page.text())
        page.run("activity.state='running';stream.onmessage()")
        self.assertIn('Agent 1 · idle', page.run("document.querySelector('#inspector').innerText"))
        self.assertEqual(page.run("document.querySelector('[data-metric=running] b').textContent"), '1')

    def test_desktop_project_rail_summary_and_keyboard(self):
        page = self.open_page(DESKTOP, """
          window.fetch=async()=>({ok:true,json:async()=>[
            {name:'a',title:'Atlas',work:[{id:'1',state:'building',title:'Map',activity:{agent:'Agent 1',state:'running'}}],decisions:[]},
            {name:'b',title:'Reader',work:[{id:'2',state:'ready',title:'Pages'}],decisions:[]}]})
        """)
        self.assertTrue(page.run("!!document.querySelector('#projects a')?.offsetWidth"))
        self.assertEqual(page.run("document.querySelector('[data-metric=running] b').textContent"), "1")
        page.click('#projects a[href="#inbox?project=b"]')
        self.assertEqual(page.run("document.querySelector('[data-metric=running] b').textContent"), "0")
        page.run("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'2',bubbles:true}))")
        self.assertEqual(page.run('location.hash'), '#work?project=b')
        self.assertEqual(page.run("document.querySelector('#inspector h2').innerText"), 'Recent activity')
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
        page.set_viewport(PHONE)
        self.assertFalse(page.run("!!document.querySelector('#projects').offsetWidth"))

    def test_shown_preview_accepts_wrapped_web_links(self):
        page = self.open_page((320,720), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'App',decisions:[],
            work:[{id:'A',title:'Preview',state:'shown',results:[{url:'<https://example.org/demo>'}],
              evidence:[{url:'<https://example.org/proof>'},{url:'<file:///private>'}]}]}]})
        """)
        page.click('#views a[href="#reviews"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.resource')].map(a=>a.href)"),
                         ['https://example.org/demo', 'https://example.org/proof'])

    def test_navigation_focus_skips_heading_outline_but_keeps_keyboard_ring(self):
        page = self.review_workspace_page((320,720))
        page.click('#views a[href="#topology"]')
        self.assertTrue(page.run("document.activeElement.matches('#content h2')"))
        self.assertEqual(page.run("getComputedStyle(document.activeElement).outlineStyle"), "none")
        page.click('#views a[href="#reviews"]')
        page.click('.review-focus')
        page.click('.review-steps [aria-label="Next change"]')
        self.assertTrue(page.run("document.activeElement.matches('.review-sheet h3')"))
        self.assertEqual(page.run("getComputedStyle(document.activeElement).outlineStyle"), "none")
        page.send('Input.dispatchKeyEvent', type='rawKeyDown', key='Tab', code='Tab', windowsVirtualKeyCode=9)
        page.send('Input.dispatchKeyEvent', type='keyUp', key='Tab', code='Tab', windowsVirtualKeyCode=9)
        self.assertTrue(page.run("document.activeElement.matches('a,button,summary')"))
        self.assertEqual(page.run("getComputedStyle(document.activeElement).outlineStyle"), "solid")

    def test_mobile_graph_keeps_camera_and_relation_focus(self):
        page = self.open_page((390,820), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Atlas',decisions:[],work:
            Array.from({length:8},(_,i)=>({id:String(i),title:'Task '+i,state:'building',
              blockedBy:i?[String(i-1)]:[]}))}]})
        """)
        page.click('#views a[href="#topology"]')
        def settle():
            page.run("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
        for full in (False, True):
            if full:
                page.click('[aria-label="Full screen"]')
                settle()
            page.click('[aria-label="Zoom in"]')
            camera="document.querySelector('.graph-window').__zoom"
            midpoint="document.querySelector('.graph-window').clientHeight/2-"+camera+".y"
            before=page.run(camera)
            y=page.run(midpoint)
            page.run("document.querySelector('.graph-node').focus()")
            page.send("Input.dispatchKeyEvent",type="keyDown",key="Enter",code="Enter",windowsVirtualKeyCode=13,text="\r")
            page.send("Input.dispatchKeyEvent",type="keyUp",key="Enter",code="Enter",windowsVirtualKeyCode=13)
            self.assertTrue(page.run("!!document.querySelector('.graph-sheet[open]')"))
            page.set_viewport((390,820 if full else 760))
            settle()
            with self.subTest(full=full, check='camera'):
                self.assertEqual(page.run(camera+'.k'),before['k'])
                self.assertAlmostEqual(page.run(midpoint),y)
            page.click('.graph-sheet .relation')
            page.send('Input.dispatchKeyEvent',type='rawKeyDown',key='Escape',code='Escape',windowsVirtualKeyCode=27)
            page.send('Input.dispatchKeyEvent',type='keyUp',key='Escape',code='Escape',windowsVirtualKeyCode=27)
            settle()
            with self.subTest(full=full, check='focus'):
                self.assertEqual(page.run("document.activeElement.dataset.work"),'1')

    def test_mobile_graph_touch_sheet_layout_and_fullscreen(self):
        page = self.open_page((390,820), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Atlas',decisions:[],work:[
            {id:'A',title:'Library',state:'building',activity:{agent:'A',thread:'t3-thread://v2/env/worker'}},
            {id:'B',title:'Reader',state:'planned',blockedBy:['A'],activity:{agent:'B',parentAlias:'A'}}]}]})
        """)
        page.send('Emulation.setTouchEmulationEnabled',enabled=True,maxTouchPoints=2)
        page.click('#views a[href="#topology"]')
        self.assertTrue(page.run("""const [a,b]=document.querySelectorAll('.graph-node')
          a.offsetTop+a.offsetHeight<b.offsetTop && a.offsetLeft===b.offsetLeft"""))
        page.click('[aria-label="Full screen"]')
        page.run("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
        self.assertTrue(page.run("document.querySelector('.graph-window').offsetHeight>innerHeight*.65"))
        x,y=page.run("""const rect=document.querySelector('.graph-node').getBoundingClientRect();
          [rect.x+rect.width/2,rect.y+rect.height/2]""")
        def touch(kind,*points):
            page.send('Input.dispatchTouchEvent',type='touch'+kind,
                      touchPoints=[dict(x=x+dx,y=y+dy,id=i) for i,(dx,dy) in enumerate(points)])
        touch('Start',(0,0))
        touch('End')
        self.assertEqual(page.run("document.querySelector('.graph-sheet[open] .thread-link').href"),'https://app.t3.codes/threads/env/worker')
        page.click('.graph-sheet .relation')
        self.assertEqual(page.run("document.querySelector('.graph-sheet h3').textContent"),'Reader')
        page.click('[aria-label="Close details"]')
        camera="document.querySelector('.graph-window').__zoom"
        before=page.run(camera)
        touch('Start',(0,0))
        touch('Move',(26,34))
        touch('End')
        self.assertGreater(page.run(camera+'.x'),before['x'])
        touch('Start',(-30,0),(30,0))
        touch('Move',(-58,0),(58,0))
        touch('End')
        self.assertGreater(page.run(camera+'.k'),before['k'])
        page.click('[aria-label="Group by agent"]')
        self.assertTrue(page.run("""const labels=document.querySelectorAll('.graph-group')
          labels.length===3 && labels[2].offsetTop>labels[1].offsetTop"""))
        page.click('[aria-label="Exit full screen"]')
        page.run("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
        self.assertTrue(page.run("document.activeElement.matches('.graph-expand')"))
        page.click('[aria-label="Show list"]')
        self.assertEqual(page.run("document.querySelectorAll('.diagram .node').length"),2)
        page.click('[aria-label="Show graph"]')
        self.assertTrue(page.run("!!document.querySelector('.graph-group') && document.body.scrollWidth<=innerWidth"))

        page.click('[aria-label="Full screen"]')
        for size in [(1200,820),(320,720)]:
            page.set_viewport(size)
            page.run("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
            self.assertTrue(page.run("document.querySelector('.graph-window').offsetWidth>0 && !document.querySelector('dialog[open]')"))

    def test_view_topology_follows_dependencies_and_stacked_prs(self):
        page = self.open_page((320,720), """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'App',decisions:[],work:[
            {id:'A',title:'Library',state:'building',activity:{agent:'Agent 1'},layers:[{id:'base',status:'open'}]},
            {id:"X",title:"Obsolete",state:"scrapped"},
            {id:"C",title:"Preview",state:"building",provisionalOn:["A"]},
            {id:'B',title:'Reader',state:'planned',blockedBy:['A'],layers:[{id:'feature',stackedOn:'base',status:'open'}]}]}]})
        """)
        page.click('#views a[href="#topology"]')
        page.click('[aria-label="Show list"]')
        self.assertIn('Stacked on base', page.text())
        self.assertIn("Depends on Library · provisional", page.text())
        self.assertNotIn("Obsolete", page.text())
        self.assertIn('Waiting for Library', page.text())
        page.click('.relation')
        self.assertEqual(page.run("document.activeElement.querySelector('h3').textContent"), 'Library')
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_view_reviews_shows_evidence_and_routes_approval(self):
        page = self.open_page((320,720), r"""
          window.fetch=async(path,request)=>path==='/reply'?(window.sent=JSON.parse(request.body),{ok:true}):({ok:true,json:async()=>[{name:'app',title:'App',
            decisions:[{id:'D',key:'d',question:'Ship?',blocks:[{id:'A',phase:'landing'}],replies:[]}],
            work:[{id:'A',key:'current',title:'Build',state:'ready',diff:'-old\n+<img onerror=alert()>',
              layers:[{id:'L',status:'open',url:'<https://github.com/org/repo/pull/2>'}]}]}]})
        """)
        page.click('#views a[href="#reviews"]')
        page.click('.patch summary')
        self.assertIn('+<img onerror=alert()>', page.text())
        self.assertFalse(page.run("!!document.querySelector('.patch img,.seen')"))
        self.assertEqual(page.run("document.querySelector('.outcome .resource').href"), "https://github.com/org/repo/pull/2/files")
        self.assertNotIn('Mark as reviewed', page.text())
        page.click('.feedback summary')
        page.run("document.querySelector('textarea').value='Adjust spacing'")
        page.click('.composer .primary')
        self.assertEqual(page.run("window.sent"), dict(name='app', action='feedback', keys=['current'], text='Adjust spacing'))
        page.click('.gate')
        self.assertEqual(page.run("location.hash"), '#inbox/app%2FD?project=app')
        self.assertEqual(page.run("document.querySelector('article h2').textContent"), 'Ship?')

    def test_view_work_updates_activity_and_blockers(self):
        page = self.open_page((320,720), """
          window.board=[{name:'app',title:'App',decisions:[],work:[
            {id:'A',title:'Build',state:'building',activity:{agent:'Agent 1',state:'running',at:'2026-12-29T12:00:00Z'}},
            {id:'B',title:'Release',state:'planned',blockedBy:['A']}]}]
          window.fetch=async()=>({ok:true,json:async()=>structuredClone(board)})
        """)
        page.click('#views a[href="#work"]')
        self.assertIn('Agent 1 · running', page.text())
        self.assertIn('Waiting for Build', page.text())
        page.run("board[0].work[0].activity.state='idle';Coordinator.load()")
        self.assertIn('Agent 1 · idle', page.text())
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_view_inbox_filters_decisions_and_preserves_scope(self):
        page = self.recommendation_page()
        page.click('#scope button')
        page.click('#picker div:last-child button:nth-child(2)')
        self.assertEqual(page.run("document.querySelector('#views [aria-current]')?.hash"), "#inbox?project=app")
        page.click('#focus-confirm')
        self.assertIn("Publish?", page.text())
        self.assertNotIn("Choose a?", page.text())
        page.click(".hero button")
        self.assertFalse(page.run("!!document.querySelector('.steps,.accept-all')"))
        page.click(".back")
        self.assertEqual(page.run("location.hash"), "#confirm?project=app")
        page.click('#focus-confirm')
        self.assertIn("Choose a?", page.text())
        self.assertNotIn("Choose c?", page.text())

    def setUp(self):
        self.set_up_site()
        scripts = Path(__file__).parent
        shutil.copytree(scripts / "type", self.page_file.parent / "type")
        for asset in ("inbox.js", "inbox.css", "components.html"):
            shutil.copy(scripts / asset, self.page_file.parent)
        html = (scripts / "inbox.html").read_text()
        self.page_file.write_text(html)

    def recommendation_page(self):
        return self.open_page((320, 720), """
          window.picks=[]
          const quick=(key,label)=>({id:key,key,question:'Choose '+key+'?',replies:[],batchChoice:1,
            options:[{label:'Other',effect:'Another way',reversible:true},
              {label,effect:'Easy to change',reversible:true,recommended:true}]})
          window.projects=[
            {name:'app',title:'App',work:[],synced:100,decisions:[quick('a','Grid'),quick('b','List'),
              {id:'hold',key:'hold',question:'Publish?',replies:[],escalation:{class:'outward'}}]},
            {name:'book',title:'Book',work:[],synced:100,decisions:[quick('c','Cover')]}]
          window.fetch=async(path,req)=>{
            if (path==='/board') return {ok:true,json:async()=>structuredClone(projects)}
            const body=JSON.parse(req.body)
            picks.push(body)
            if (window.rejectBatch) return {ok:false,status:409}
            for(const [name,key] of body.picks) {
              const card=projects.find(p=>p.name===name).decisions.find(d=>d.key===key)
              card.replies.push({action:'answer',text:card.options[1].label,sent:false})
              delete card.batchChoice
            }
            return {ok:true}
          }
        """)

    def test_batch_tracks_current_decisions_after_an_unchanged_poll(self):
        page = self.recommendation_page()
        page.click('.accept-all')
        page.run("projects[0].synced++;Coordinator.load()")
        page.run("""
          const save=window.fetch
          window.fetch=(path,req)=>path==='/board'?new Promise(()=>{}):save(path,req)
        """)
        page.click('#recommendations .primary')
        self.assertEqual(len(page.run('picks')), 1)
        self.assertFalse(page.run("!!document.querySelector('.accept-all')"))

    def test_search_and_review_selection_survive_navigation(self):
        page = self.review_workspace_page((1320,860))
        page.click('#views a[href="#reviews"]')
        page.click('.review-queue button:nth-child(2)')
        page.click('#views a[href="#work"]')
        page.click('#views a[href="#reviews"]')
        self.assertIn('Export', page.run("document.querySelector('.review-sheet h3').innerText"))
        page.click('[aria-label="Search"]')
        page.run("const q=document.querySelector('input[type=search]');q.value='Photos';q.dispatchEvent(new Event('input',{bubbles:true}))")
        page.click('#views a[href="#work"]')
        page.run("new Promise(resolve=>{addEventListener('popstate',()=>resolve(true),{once:true});history.back()})")
        self.assertEqual(page.run("document.querySelector('input[type=search]').value"), 'Photos')

    def test_stale_review_is_scoped_to_its_version(self):
        page = self.review_workspace_page((1320,860))
        page.run("board[0].work[0].state='landed';Coordinator.load()")
        page.click('#views a[href="#reviews"]')
        page.run("board[0].work[0].key='a2';Coordinator.load()")
        self.assertTrue(page.run("!!document.querySelector('.refresh-review')"))
        page.click('.review-queue button:nth-child(2)')
        self.assertTrue(page.run("!!document.querySelector('.review-mark')"))
        page.run("board[0].work[1].key='b2';Coordinator.load()")
        self.assertTrue(page.run("!!document.querySelector('.refresh-review')"))
        page.click('.review-queue button:first-child')
        self.assertTrue(page.run("!!document.querySelector('.refresh-review')"))

    def test_review_accepts_only_previewed_recommendations_across_projects(self):
        page = self.recommendation_page()
        page.click('.hero button')
        page.click('.accept-all')
        preview = page.run("document.querySelector('#recommendations').innerText")
        for expected in ('Grid', 'List', 'Cover', 'Easy to change', 'Accept 3'):
            self.assertIn(expected, preview)
        self.assertNotIn('Publish?', preview)
        self.assertTrue(page.run("document.querySelector('#recommendations').scrollWidth<=innerWidth"))
        self.assertEqual(page.run("picks"), [])
        page.click('#recommendations .pick:nth-child(2) input')
        page.click('#recommendations .primary')
        self.assertEqual(page.run("picks"), [dict(action='accept-recommendations', picks=[['app','a'],['book','c']])])
        self.assertIn('Answer 2', page.text())
        self.assertIn('Answered', page.text())
        self.assertIn('Publish?', page.text())

    def test_asked_question_not_offered_while_board_refresh_pending(self):
        page = self.recommendation_page()
        page.click('.message')
        page.click('.ask')
        page.run("""
          window.fetch=async path=>path==='/board'?new Promise(()=>{}):{ok:true}
          document.querySelector('textarea').value='Wait?'
          document.querySelector('.composer .plain').click()
        """)
        page.click('.accept-all')
        self.assertNotIn('Grid', page.run("document.querySelector('#recommendations').innerText"))

    def test_retry_preserves_deselection(self):
        page = self.recommendation_page()
        page.run("window.fetch=async()=>({ok:false,status:503})")
        page.click('.accept-all')
        page.click('#recommendations .pick:nth-child(2) input')
        page.click('#recommendations .primary')
        page.run("if (!document.querySelector('#recommendations').open) document.querySelector('.accept-all').click()")
        self.assertEqual(page.run("document.querySelector('#recommendations .primary').innerText"), 'Accept 2')

    def test_batch_shows_recommended_and_shared_images_without_toggling_choice(self):
        page = self.recommendation_page()
        page.run("""
          const card=projects[0].decisions[0]
          card.options[0].image='files/other.png'
          card.options[1].image='files/grid.png'
          card.media=['both.png','other.png','grid.png'].map(file=>({file,caption:file}))
          Coordinator.load()
        """)
        page.click('.accept-all')
        self.assertEqual(page.run("[...document.querySelectorAll('#recommendations img')].map(i=>i.getAttribute('src'))"),
                         ['/media/both.png', '/media/grid.png'])
        page.click('#recommendations figure button')
        self.assertEqual(page.run("document.querySelectorAll('dialog[open]').length"), 2)
        page.click('dialog [aria-label="Close image"]')
        self.assertEqual(page.run("document.querySelector('#recommendations .primary').innerText"), 'Accept 3')

    def test_cancel_batch_stops_playback_and_allows_refresh(self):
        page = self.recommendation_page()
        page.run("projects[0].decisions[0].media=[{file:'demo.mp4'}];Coordinator.load()")
        page.click('.accept-all')
        page.run("""
          const video = document.querySelector('#recommendations video')
          const canvas = document.createElement('canvas')
          video.muted = true
          video.srcObject = canvas.captureStream()
          canvas.getContext('2d').fillRect(0,0,10,10)
          video.play()
        """)
        self.assertFalse(page.run("video.paused"))
        page.run("""
          new Promise(resolve=>{
            document.querySelector('#recommendations').addEventListener('close',()=>resolve(),{once:true})
            document.querySelector('#recommendations .cancel').click()
          })
        """)
        page.run("projects[0].decisions[0].question='Refreshed?';Coordinator.load()")
        self.assertTrue(page.run("video.paused"))
        self.assertIn('Refreshed?', page.text())

    def test_later_survives_enabling_batch_review(self):
        page = self.recommendation_page()
        page.run("delete projects[0].decisions[0].batchChoice;Coordinator.load()")
        page.click('.message')
        page.click('.later')
        page.run("projects[0].decisions[0].batchChoice=1;Coordinator.load()")
        page.click('.accept-all')
        self.assertNotIn('Grid', page.run("document.querySelector('#recommendations').innerText"))
        self.assertIn('Accept 2', page.run("document.querySelector('#recommendations').innerText"))

    def test_batch_omits_drafts_and_rechecks_later_before_saving(self):
        page = self.recommendation_page()
        page.click('.message')
        page.click('.ask')
        page.run("const t=document.querySelector('textarea');t.value='Draft';t.dispatchEvent(new Event('input',{bubbles:true}))")
        page.click('.accept-all')
        self.assertNotIn('Grid', page.run("document.querySelector('#recommendations').innerText"))
        page.run("localStorage.setItem('coordinator-later/app/b','1')")
        page.click('#recommendations .primary')
        self.assertEqual(page.run("picks"), [])
        self.assertIn('Nothing saved', page.text())
        self.assertEqual(page.run("document.querySelector('textarea').value"), 'Draft')

    def test_batch_respects_scope_later_unsent_choices_and_stale_conflict(self):
        page = self.recommendation_page()
        page.click('#scope button')
        page.click('#picker div:last-child button:nth-child(2)')
        page.click('.message')
        page.click('.later')
        page.click('.accept-all')
        self.assertIn('Accept 1', page.run("document.querySelector('#recommendations').innerText"))
        page.click('#recommendations .cancel')
        self.assertEqual(page.run('picks.length'), 0)
        page.click('.message')
        page.click('.choice label')
        page.click('.back')
        self.assertFalse(page.run("!!document.querySelector('.accept-all')"))
        page.click('#scope button')
        page.click('#picker div:last-child button:first-child')
        page.run('window.rejectBatch=true')
        page.click('.accept-all')
        page.click('#recommendations .primary')
        self.assertEqual(page.run("picks[0].picks"), [['book','c']])
        self.assertIn('Nothing saved. Copy any draft, then refresh and try again.', page.text())
        self.assertNotIn('Answered', page.text())
        self.assertNotIn('Answer received', page.text())
        self.assertNotIn('Answers received', page.text())

    def test_progress_groups_counts_and_exposes_exact_active_work(self):
        page = self.open_page((320, 720), """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Library',name:'photos',goal:'Sync',synced:Date.now()/1000,
            decisions:[{id:'D1',key:'d',question:'Publish?',options:[],replies:[]}],
            work:[['done'],['landed'],['building'],['in-review'],['building','blocked'],['planned'],['scrapped']]
              .map(([state,blocked],i)=>({id:String(i),title:'Task '+i,key:String(i),state,
                active:i===2||i===3,seen:i===1,blocked,replies:[]}))
          },{title:'Second',name:'second',decisions:[],work:[],synced:123}]})
        """)
        for label in ("Needs you", "Project progress", "Recently finished", "Publish?", "Task 0"):
            self.assertIn(label, page.text())
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
        page.click('.drill')
        for label in ("2 of 6 completed", "2 active", "1 blocked", "1 planned", "Task 2", "Blocked", "Task 5"):
            self.assertIn(label, page.text())
        self.assertNotIn('Task 6', page.text())
        page.click('.back')
        page.click('.message')
        page.click('.back')
        page.click('#scope button')
        page.run("let q=document.querySelector('#picker input');q.value='Sec';q.dispatchEvent(new Event('input',{bubbles:true}))")
        page.click('#picker div:last-child button')
        self.assertIn("No decisions waiting", page.text())
        self.assertNotIn("Library", page.text())
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_later_is_local_to_a_version_and_search_finds_settled_decisions(self):
        page = self.open_page(PHONE, """
          window.board=[{name:'books',title:'Books',synced:1000,work:[],
            decisions:[{id:'a',key:'v1',question:'Publish now?',replies:[]}],
            history:[{status:'answered',date:'2026-12-27',question:'Cover?',answer:'Paper',applied:false},
              {status:'resolved',date:'2026-12-26',question:'Font?',answer:'Allo',applied:true}]
          }]
          window.fetch=async(path)=>({ok:true,json:async()=>structuredClone(board)})
        """)
        page.click('.message')
        page.click('.later')
        page.reload()
        self.assertIn('Later', page.text())
        self.assertIn('No new decisions', page.text())
        page.run("board[0].decisions[0].key='v2'; Coordinator.load()")
        self.assertIn('Needs you', page.text())
        page.click('[aria-label="History"]')
        self.assertIn('Paper', page.text())
        self.assertIn('Not yet applied', page.text())
        self.assertIn('Allo', page.text())
        page.run("const input=document.querySelector('#content input');input.value='font';input.dispatchEvent(new Event('input',{bubbles:true}))")
        self.assertIn('Allo', page.text())
        self.assertNotIn('Paper', page.text())
        page.click('[aria-label="Search"]')
        self.assertIn('Publish now?', page.text())
        self.assertIn('Cover?', page.text())

    def test_inbox_gates_name_the_phase_that_waits(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Journal',synced:1000,
            work:[{id:'a',title:'Map',state:'building',active:true},
                  {id:'b',title:'Sync',state:'planned',held:true}],
            decisions:[{id:'d',key:'v1',question:'Approve?',replies:[],
              blocks:[{id:'a',phase:'landing'},{id:'b',phase:'access'}]}]}]})
        """)
        self.assertIn('1 active', page.text())
        page.click('.message')
        self.assertIn('Map · merge', page.text())
        self.assertIn('Sync · access', page.text())

    def test_history_keeps_local_days_and_orders_offsets_by_instant(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Journal',synced:1000,work:[],
            decisions:[{id:'d',key:'v1',question:'Publish?',date:'2026-12-27'}],
            history:[{question:'First?',answer:'No',status:'resolved',date:'2026-12-28T01:00:00+03:00'},
              {question:'Second?',answer:'Yes',status:'answered',date:'2026-12-27T23:00:00Z'},
              {question:'Day?',answer:'Today',status:'answered',date:'2026-12-27'}]}]})
        """)
        page.send("Emulation.setTimezoneOverride", timezoneId="Pacific/Honolulu")
        page.reload()
        self.assertIn('27', page.run("document.querySelector('time').innerText"))
        page.click('.history-link')
        self.assertEqual(page.run("[...document.querySelectorAll('.receipt h3')].map(h=>h.innerText)"),
                         ['Second?', 'First?', 'Day?'])
        self.assertIn('27', page.run("document.querySelector('.receipt:last-child').innerText"))

    def test_opening_history_resets_search_and_reopen_only_copies(self):
        page = self.open_page(PHONE, """
          window.requests=[]
          window.fetch=async path=>{
            requests.push(path)
            return {ok:true,json:async()=>[{name:'app',title:'Journal',synced:1000,work:[],decisions:[],
              history:[{question:'Cover?',date:'2026-12-27',answer:'Blue',status:'answered',
                        reopen:'Decision D1 (revision 0123) in Journal'}]}]}
          }
        """)
        page.click('[aria-label="Search"]')
        page.run("const q=document.querySelector('#content input');q.value='missing';q.dispatchEvent(new Event('input',{bubbles:true}))")
        page.click('.back')
        page.click('.history-link')
        self.assertIn('Cover?', page.text())
        page.run("navigator.clipboard.writeText=async text=>{window.copied=text}")
        page.click('.receipt button')
        prompt = 'Decision D1 (revision 0123) in Journal'
        self.assertEqual(page.run("window.copied"), prompt)
        page.click('[aria-label="History"]')
        page.run("navigator.clipboard.writeText=async()=>{throw Error('denied')}")
        page.click('.receipt button')
        self.assertEqual(page.run("document.querySelector('.receipt textarea[readonly]').value"), prompt)
        self.assertEqual(page.run("requests"), ['/board'])

    def test_unclassified_answer_stays_visible_and_cannot_be_resubmitted(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Journal',synced:1000,work:[],
            decisions:[{id:'d',key:'v1',question:'Publish?',options:[{label:'Yes'},{label:'No'}],
              replies:[{action:'answer',sent:true,text:'No'}]}]}]})
        """)
        self.assertNotIn('No decisions waiting', page.text())
        self.assertIn('The coordinator will ask if anything else comes up.', page.text())
        self.assertIn('Answer received', page.text())
        self.assertNotIn('Confirm your answer', page.text())
        self.assertNotIn('Confirm in T3', page.text())
        page.click('.message')
        self.assertIn('No', page.text())
        self.assertIn('change your answer', page.text())
        self.assertFalse(page.run("!!document.querySelector('.actions button,textarea,.choice input:enabled')"))
        self.assertEqual(page.run("document.querySelector('.choice:has(:checked) b').innerText"), 'No')

    def test_deferred_refresh_does_not_claim_new_content_is_visible(self):
        page = self.open_page(PHONE, """
          window.board=[{name:'app',title:'Journal',synced:1000,work:[],decisions:[]}]
          window.fetch=async()=>({ok:true,json:async()=>structuredClone(board)})
        """)
        page.click('details.saved summary')
        page.run("board[0].decisions=[{id:'new',key:'new',question:'Publish?'}];board[0].synced=Date.now()/1000;Coordinator.load()")
        self.assertNotIn('Synced just now', page.text())
        page.click('#stamp button')
        self.assertIn('Publish?', page.text())
        self.assertIn('Synced just now', page.text())

    def test_pager_follows_changes_in_another_tab_without_replacing_the_draft(self):
        script = """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Journal',synced:1000,work:[],
            decisions:['First','Second','Third'].map(id=>({id,key:id,question:id}))}]})
        """
        a = self.open_page(PHONE, script)
        b = self.open_page(PHONE, script, context=a.context)
        a.click('.message')
        b.click('.message:nth-child(2)')
        self.assertIn('1 / 3', a.text())
        a.run("""
          window.field=document.querySelector('textarea')
          field.focus()
          field.value='Question'
          field.dispatchEvent(new Event('input',{bubbles:true}))
          window.changed=new Promise(resolve=>window.addEventListener('storage',()=>resolve(true),{once:true}))
          true
        """)
        b.click('.later')
        self.assertTrue(a.run("changed"))
        self.assertIn('1 / 2', a.text())
        self.assertTrue(a.run("document.activeElement===field && field.value==='Question'"))
        a.click('[aria-label=Next]')
        self.assertEqual(a.run("document.querySelector('article h2').innerText"), 'Third')
        a.click('[aria-label=Previous]')
        self.assertEqual(a.run("document.querySelector('textarea').value"), 'Question')

    def test_review_dismissal_removes_only_acknowledged_versions_with_details_open(self):
        page = self.open_page(PHONE, """
          window.work=['First','Second','Third'].map(title=>({
            key:title,title,description:'What changed',state:'done',replies:[]}))
          window.fetch=async(path,request)=>{
            if (path==='/reply') {
              const {keys}=JSON.parse(request.body)
              for (const w of work) if (keys.includes(w.key)) w.seen=true
              return {ok:true}
            }
            return {ok:true,json:async()=>[{name:'app',title:'App',work:structuredClone(work),
              decisions:[],synced:100}]}
          }
        """)
        page.click('.batch')
        page.click('details.feedback summary')
        page.click('.seen')
        self.assertEqual(page.run("[...document.querySelectorAll('article h3')].map(h=>h.innerText)"),
                         ['Second', 'Third'])
        page.click('details.feedback summary')
        page.click('[data-batch]')
        self.assertFalse(page.run("!!document.querySelector('.batch,.seen,[data-batch]')"))
        self.assertIn('No decisions waiting', page.text())
        self.assertTrue(page.run("work.every(w=>w.seen)"))
        page.run("work[0].key='updated';work[0].seen=false;Coordinator.load()")
        self.assertEqual(page.run("document.querySelector('.batch b').innerText"), 'First')

    def test_delayed_refresh_after_ask_protects_follow_up_until_explicit_refresh(self):
        page = self.open_page(PHONE, """
          window.card={id:'q',key:'old',question:'Publish?',replies:[]}
          window.fetch=async path=>{
            if (path==='/reply') {
              card.key='new'
              card.question='Publish the revised version?'
              return {ok:true}
            }
            if (card.key==='new' && !window.resume) await new Promise(resolve=>window.resume=resolve)
            return {ok:true,json:async()=>[{name:'app',title:'App',work:[],synced:100,
              decisions:[structuredClone(card)]}]}
          }
        """)
        page.click('.message')
        page.run("document.querySelector('textarea').value='Why?';document.querySelector('.composer .plain').click()")
        self.assertEqual(page.run("document.querySelector('textarea').value"), '')
        page.run("""
          window.followUp=document.querySelector('textarea')
          followUp.focus()
          followUp.value='What about timing?'
          followUp.dispatchEvent(new Event('input',{bubbles:true}))
          resume()
        """)
        self.assertTrue(page.run("document.activeElement===followUp && followUp.value==='What about timing?'"))
        self.assertNotIn('revised version', page.text())
        page.click('#stamp button')
        self.assertIn('Publish the revised version?', page.text())
        self.assertEqual(page.run("document.querySelector('textarea').value"), '')

    def test_save_with_no_response_does_not_claim_success_or_failure(self):
        page = self.recommendation_page()
        page.run("window.fetch=async()=>{throw Error('connection lost')}")
        page.click('.accept-all')
        page.click('#recommendations .primary')
        self.assertIn('We couldn’t tell if this saved. Refresh to check before trying again.', page.text())
        self.assertNotIn('Nothing saved', page.text())
        self.assertNotIn('Saved ·', page.text())
        self.assertTrue(page.run("!!document.querySelector('.accept-all')"))

    def test_answer_receipt_survives_failed_refresh_and_recovers(self):
        page = self.open_page(PHONE, """
          window.posts=0
          window.offline=false
          window.card={id:'a',key:'v1',question:'Publish?',replies:[],
            options:[{label:'Wait',recommended:true,reversible:true}]}
          window.fetch=async path=>{
            if (path==='/reply') {
              posts++
              offline=true
              card.replies.push({action:'answer',text:'Wait',sent:true})
              return {ok:true}
            }
            if (offline) throw Error('offline')
            return {ok:true,json:async()=>[{title:'App',name:'app',decisions:[structuredClone(card)],work:[],synced:100}]}
          }
        """)
        page.click('.message')
        page.run("Coordinator.load()")
        page.click('.actions .primary')
        self.assertIn('Offline', page.text())
        self.assertIn('Saved · waiting for delivery', page.text())
        self.assertNotIn('Answer received', page.text())
        self.assertNotIn('Delivered to T3', page.text())
        page.click('.message')
        self.assertIn('Wait', page.run("document.querySelector('.reply').innerText"))
        self.assertFalse(page.run("!!document.querySelector('.actions button,textarea,.choice input:enabled')"))
        page.run("window.offline=false;Coordinator.load()")
        self.assertIn('Delivered to T3', page.text())
        self.assertNotIn('Offline', page.text())
        self.assertEqual(page.run("posts"), 1)

    def test_slow_polls_finish_and_forced_refresh_supersedes_an_older_poll(self):
        page = self.open_page(PHONE, """
          window.requests=[]
          window.fetch=()=>new Promise(resolve=>requests.push(title=>resolve({
            ok:true,json:async()=>[{name:'app',title,synced:100,work:[],decisions:[{key:'a',question:title}]}]
          })))
        """)
        page.run("Coordinator.load();requests[0]('First');true")
        self.assertIn('First', page.text())
        self.assertEqual(page.run('requests.length'), 1)
        page.run("Coordinator.load();Coordinator.load();requests[1]('Second');true")
        self.assertIn('Second', page.text())
        page.run("Coordinator.load();Coordinator.load(true);requests[3]('Newest');true")
        page.run("requests[2]('Older');true")
        self.assertIn('Newest', page.text())
        self.assertNotIn('Older', page.text())

    def test_navigation_during_save_cannot_misattribute_the_receipt(self):
        page = self.open_page(PHONE, """
          window.cards=['First','Second'].map(id=>({id,key:id,question:id,replies:[]}))
          window.fetch=async path=>path==='/reply'?new Promise(resolve=>window.finish=()=>{
            cards[0].replies.push({text:'Yes',action:'answer',sent:false})
            resolve({ok:true})
          }):{ok:true,json:async()=>[{name:'app',title:'App',synced:100,work:[],decisions:structuredClone(cards)}]}
        """)
        page.click('.message')
        page.run("document.querySelector('textarea').value='Yes';document.querySelector('.composer .primary').click()")
        page.click('[aria-label=Next]')
        self.assertIn('Second', page.text())
        self.assertTrue(page.run("document.querySelector('#content').inert"))
        page.run("finish()")
        self.assertFalse(page.run("document.querySelector('#content').inert"))
        self.assertIn('Second', page.text())
        self.assertNotIn('Saved', page.text())
        page.click('.back')
        self.assertIn('Yes', page.text())

    def test_later_in_two_tabs_does_not_overwrite_other_choices(self):
        script = """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'app',title:'Journal',synced:1000,work:[],
            decisions:['First','Second'].map(id=>({id,key:id,question:id}))}]})
        """
        a = self.open_page(PHONE, script)
        b = self.open_page(PHONE, script, context=a.context)
        a.click('.message')
        b.click('.message:last-child')
        a.click('.later')
        b.click('.later')
        a.reload()
        self.assertIn('Later · 2', a.text())
        a.click('.saved summary')
        a.click('.saved .message')
        a.click('.later')
        b.reload()
        self.assertIn('Later · 1', b.text())
        self.assertIn('First', b.text())

    def test_inbox_only_says_caught_up_after_delivery_and_without_other_decisions(self):
        page = self.open_page((320, 760), """
          window.card={id:'a',key:'a',question:'Publish?',escalation:{class:'outward'},
            replies:[{action:'answer',sent:false,text:'Yes'}]}
          window.project={name:'one',title:'Notes',work:[],decisions:[card]}
          window.fetch=async()=>({ok:true,json:async()=>[structuredClone(project)]})
        """)
        heading = "document.querySelector('.hero h2').innerText"
        self.assertEqual(page.run(heading), 'Waiting for delivery')
        self.assertIn('Confirm marked answers in T3 after delivery.', page.text())
        self.assertEqual(page.run("document.querySelector('#focus-confirm').innerText"), 'Show T3 decisions · 1')
        self.assertNotIn('Confirm in T3 ·', page.text())
        page.click('[data-queue="To decide"]')
        self.assertEqual(page.run(heading), 'Waiting for delivery')
        page.click('[data-queue="All"]')
        page.run("card.replies[0].sent=true;Coordinator.load()")
        self.assertEqual(page.run(heading), 'Confirm your answer')
        self.assertIn('Confirm in T3 · 1', page.text())
        page.run("delete card.escalation;card.replies[0].sent=false;Coordinator.load()")
        self.assertEqual(page.run(heading), 'Waiting for delivery')
        page.run("card.replies[0].sent=true;Coordinator.load()")
        self.assertEqual(page.run(heading), 'You’re caught up')
        page.run("project.work=[{id:'w',title:'Card',state:'done',replies:[{action:'feedback',text:'Fix',sent:false}]}];Coordinator.load()")
        self.assertEqual(page.run(heading), 'Waiting for delivery')
        page.run("project.work=[];project.decisions.push({id:'b',key:'b',question:'Ship?'});Coordinator.load()")
        self.assertEqual(page.run(heading), 'Needs you')
        page.click('.message')
        page.click('.later')
        self.assertEqual(page.run(heading), 'No new decisions')
        page.run("project.undelivered=[{action:'answer',item:'c',text:'Wait'}];Coordinator.load()")
        self.assertEqual(page.run(heading), 'Check undelivered replies')
        self.assertIn('Not delivered · 1', page.text())

    def test_sent_reserved_choice_still_needs_confirmation_in_t3(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'One',title:'Notes',work:[],synced:1000,
            decisions:[{id:'q',key:'v1',question:'Publish?',escalation:{class:'outward'},
              replies:[{action:'answer',sent:true,text:'Publish the sample'}]}]}]})
        """)
        self.assertNotIn('No decisions waiting', page.text())
        self.assertIn('Confirm your answer', page.text())
        self.assertIn('Your answer won’t take effect until you confirm it in T3.', page.text())
        self.assertIn('Publish the sample', page.text())
        self.assertFalse(page.run("!!document.querySelector('.hero button')"))

    def test_mixed_choices_warn_conditionally_then_follow_the_submitted_answer(self):
        for pick, needs_confirmation in [('Keep', False), ('Replace', True)]:
            with self.subTest(pick=pick):
                page = self.open_page((371, 760), """
                  const d={id:'q',key:'v1',question:'Keep the current layout?',escalation:{class:'product'},
                    options:[{label:'Keep',reversible:true,recommended:true},{label:'Replace',reversible:false}]}
                  window.confirm=()=>true
                  window.fetch=async(path,req)=>{
                    if(path==='/reply') d.replies=[{action:'answer',text:JSON.parse(req.body).text,sent:true}]
                    return {ok:true,json:async()=>[{name:'one',title:'Photos',work:[],decisions:[structuredClone(d)]}]}
                  }
                """)
                page.click('.message')
                if pick == 'Replace':
                    page.click('.choice:last-child label')
                self.assertEqual(page.run("document.querySelector('.actions .primary').innerText"), pick)
                expected = ('“Replace” won’t take effect until you confirm it in T3.' if needs_confirmation
                            else '“Keep” can take effect without confirmation in T3.')
                self.assertEqual(page.run("document.querySelector('.pending').innerText"), expected)
                self.assertNotIn('only after you confirm', page.text())
                page.click('.actions .primary')
                self.assertEqual(page.run("document.querySelector('.hero h2').innerText"),
                                 'Confirm your answer' if needs_confirmation else 'You’re caught up')
                page.click('.message')
                self.assertNotIn(expected, page.text())
                self.assertEqual('only after you confirm' in page.text(), needs_confirmation)

    def test_two_delivered_design_answers_require_no_follow_up(self):
        page = self.open_page((320, 740), """
          const decisions=['Layout','Color'].map(id=>({id,key:id,question:id+'?',escalation:{class:'product'},
            options:[{label:'Keep',reversible:true},{label:'Change',reversible:true}],
            replies:[{action:'answer',text:'Keep',sent:true}],blocks:[{id,phase:'start'}]}))
          const work=decisions.map(({id})=>({id,title:id,state:'planned',held:true}))
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Photos',work,decisions}]})
        """)
        self.assertEqual(page.run("document.querySelector('.hero h2').innerText"), 'You’re caught up')
        self.assertEqual(page.run("document.querySelector('.hero + .group').innerText"), 'Answers received')
        self.assertIn('The coordinator will ask if anything else comes up.', page.text())
        self.assertTrue(page.run("document.fonts.ready.then(()=>{const p=document.querySelector('.hero + .group + .summary');"
                                 "return p.scrollHeight<=p.clientHeight+1})"))
        self.assertNotIn('confirm', page.text().lower())
        self.assertFalse(page.run("!!document.querySelector('#views .decision, .hero button, #focus-confirm')"))
        page.click('#views a[href="#work"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.gate')].map(a=>a.innerText)"),
                         ['Answer received', 'Answer received'])
        self.assertNotIn('Needs you', page.text())
        self.assertNotIn('Needs attention', page.text())

    def test_only_consequential_answers_ask_for_confirmation_in_t3(self):
        page = self.open_page(PHONE, """
          const card=(id,extra)=>({id,key:id,question:id+'?',escalation:{class:'product'},
            options:[{label:'Keep',reversible:true},{label:'Drop',reversible:false}],
            replies:[{action:'answer',sent:true,text:'Keep'}],...extra})
          window.fetch=async()=>({ok:true,json:async()=>[{name:'One',title:'Notes',work:[],synced:1000,decisions:[
            card('Look'),card('Start',{blocks:[{id:'w',phase:'start'}]}),
            card('Merge',{blocks:[{id:'w',phase:'landing'}]}),
            card('Final',{replies:[{action:'answer',sent:true,text:'Drop'}]}),
            card('Typed',{replies:[{action:'answer',sent:true,text:'Something else'}]}),
            card('Twins',{options:[{label:'Keep',reversible:true},{label:'Keep',reversible:true}]}),
            card('Unclassed',{escalation:undefined,blocks:[{id:'w',phase:'landing'}]}),
            card('Access',{escalation:{class:'access'}})]}]})
        """)
        rows = "[...document.querySelectorAll('.message h3')].map(h=>h.innerText)"
        self.assertEqual(page.run("document.querySelector('#views .badge').firstChild.textContent"), '6')
        self.assertIn('Confirm in T3 · 6', page.text())
        self.assertEqual(page.run(rows), ['Merge?', 'Unclassed?', 'Final?', 'Typed?', 'Twins?', 'Access?', 'Start?', 'Look?'])
        self.assertIn('These answers won’t take effect until you confirm them in T3.', page.text())
        self.assertIn('Answers received', page.text())
        self.assertIn('The coordinator will ask if anything else comes up.', page.text())
        self.assertNotIn('You’re caught up', page.text())
        page.click('#focus-confirm')
        self.assertEqual(page.run(rows), ['Merge?', 'Unclassed?', 'Final?', 'Typed?', 'Twins?', 'Access?'])
        page.run("[...document.querySelectorAll('.message')].find(m=>m.innerText.includes('Unclassed')).click()")
        self.assertIn('Your answer takes effect only after you confirm it in the T3 conversation.', page.text())

    def test_project_row_counts_planned_work_left_after_completed_work(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'one',title:'Atlas',decisions:[],
            work:Array.from({length:29},(_,i)=>({id:String(i),title:'Task '+i,state:i?'done':'planned'}))}]})
        """)
        self.assertEqual(page.run("document.querySelector('.drill .state').innerText"), '1 planned')
        self.assertIn('28 of 29 completed', page.text())

    def test_planned_work_stays_calm_and_real_blockers_stay_loud(self):
        page = self.open_page((371, 760), """
          const later={id:'a',title:'Later',state:'planned',blocked:'Planned for Beta 2.'}
          window.fetch=async()=>({ok:true,json:async()=>[
            {name:'one',title:'Atlas',next:'Ship it.',decisions:[],work:[later]},
            {name:'two',title:'Books',decisions:[],work:[later,{id:'b',title:'Stuck',state:'building',blocked:'No device'},
              {id:'c',title:'Asked',state:'planned',blocked:'Not started.',held:true}]}]})
        """)
        self.assertEqual(page.run("[...document.querySelectorAll('.drill')].map(r=>[r.querySelector('.state').innerText,r.querySelector('.summary').innerText])"),
                         [['Planned', 'Ship it.'], ['Blocked', 'No device']])
        page.click('#views a[href="#work"]')
        self.assertEqual(page.run("[...document.querySelectorAll('.eyebrow')].map(e=>e.innerText)"),
                         ['Decisions and blockers · 2', 'Planned · 2'])
        self.assertEqual(page.run("[...document.querySelectorAll('.reason.blocked')].map(e=>e.innerText)"), ['No device'])
        self.assertEqual(page.text().count('Planned for Beta 2.'), 2)

    def test_failed_starts_and_held_blockers_stay_visible(self):
        page = self.open_page((1320, 860), """
          window.fetch=async()=>({ok:true,json:async()=>[
            {name:'one',title:'Atlas',next:'Ship it.',decisions:[],work:[
              {id:'a',title:'Base',state:'building'},
              {id:'b',title:'After',state:'planned',blockedBy:['a'],blocked:'Planned for Beta 2.'},
              {id:'f',title:'Next',state:'building',blockedBy:['a']}]},
            {name:'two',title:'Books',next:'Ship it.',decisions:[],work:[
              {id:'c',title:'Launch',state:'planned',blocked:'Could not start.',failing:true}]},
            {name:'three',title:'Cards',next:'Ship it.',decisions:[],work:[
              {id:'d',title:'Device',state:'building',blocked:'No device',held:true}]},
            {name:'four',title:'Drafts',next:'Ship it.',decisions:[],work:[
              {id:'e',title:'Asked',state:'planned',failing:true,held:true}]}]})
        """)
        self.assertEqual(page.run("[...document.querySelectorAll('.drill')].map(r=>[r.querySelector('.state').innerText,r.querySelector('.summary').innerText])"),
                         [['In progress', 'Ship it.'], ['Blocked', 'Start failed · Could not start.'],
                          ['On hold', 'No device'], ['On hold', 'Start failed']])
        self.assertEqual(page.run("document.querySelector('[data-metric=blocked] span').innerText"), 'Decisions and blockers')
        self.assertEqual(page.run("document.querySelector('[data-metric=blocked] b').innerText"), '3')
        page.click('#views a[href="#work"]')
        self.assertIn('Decisions and blockers · 3', page.text())
        self.assertIn('Waiting · 2', page.text())
        self.assertEqual(page.run("[...document.querySelectorAll('.reason.blocked')].map(e=>e.innerText).sort()"),
                         ['No device', 'Start failed', 'Start failed · Could not start.'])

    def test_typed_answer_warns_when_it_will_need_confirmation(self):
        page = self.open_page(PHONE, """
          window.fetch=async()=>({ok:true,json:async()=>[{name:'One',title:'Notes',work:[],synced:1000,decisions:[
            {id:'q',key:'q',question:'Layout?',escalation:{class:'product'},replies:[],
              options:[{label:'Grid',recommended:true,reversible:true},{label:'List',reversible:true}]}]}]})
          window.type=text=>{const t=document.querySelector('.composer textarea');t.value=text;
            t.dispatchEvent(new Event('input',{bubbles:true}));
            return new Promise(done=>setTimeout(()=>done(document.body.innerText.includes('only after you confirm it')),100))}
        """)
        page.click('.message')
        page.click('.ask')
        self.assertEqual([page.run(f"type({text!r})") for text in ('', 'Something else', ' List ', '')],
                         [False, True, False, False])

    def test_withheld_review_update_does_not_claim_the_inbox_is_clear(self):
        page = self.open_page((1320, 860), """
          window.EventSource=class {constructor(){window.stream=this} close(){}}
          window.board={name:'One',title:'Notes',synced:1000,work:[{id:'w',key:'v1',title:'Cover',state:'done',replies:[]}],
            decisions:[{id:'a',key:'a',question:'Layout?',replies:[{action:'answer',sent:true,text:'Grid'}]}]}
          window.fetch=async()=>({ok:true,json:async()=>[structuredClone(board)]})
        """)
        wait = "new Promise(done=>setTimeout(done,300))"
        self.assertIn('You’re caught up', page.text())
        page.click('#views a[href="#reviews"]')
        page.run("board.work[0].key='v2';board.decisions.push({id:'b',key:'b',question:'Publish?',replies:[]});stream.onmessage()")
        page.run(wait)
        page.click('#views a[href="#inbox"]')
        self.assertNotIn('You’re caught up', page.text())
        page.run("stream.onmessage()")
        page.run(wait)
        self.assertIn('Publish?', page.text())

    def test_same_choice_in_two_projects_can_be_deferred_and_drafted_independently(self):
        page = self.open_page(PHONE, """
          window.board=['One','Two'].map(name=>({name,title:name,work:[],synced:1000,
            decisions:[{id:'q',key:'same',question:'Layout?',replies:[],options:[
              {label:'Grid',recommended:true,reversible:true},{label:'List',reversible:true}]}]}))
          window.fetch=async()=>({ok:true,json:async()=>structuredClone(board)})
        """)
        page.click('.message')
        page.click('.choice:last-child label')
        page.run("board[1].next='Build';document.activeElement.blur();Coordinator.load()")
        self.assertEqual(page.run("document.querySelector('.actions .primary').innerText"), 'List')
        page.click('.later')
        self.assertIn("Answer 1", page.text())
        page.click('.hero button')
        self.assertEqual(page.run("document.querySelector('.kicker').innerText"), 'Two')
        self.assertEqual(page.run("document.querySelector('.actions .primary').innerText"), 'Grid')

    def test_previews_are_separate_from_completed_and_active_work(self):
        page = self.open_page(PHONE, """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Library',name:'photos',goal:'One release',synced:window.lastSync||1000,
            decisions:[],next:'Compare keyboard input.',work:[
              ...Array.from({length:6},(_,i)=>({id:String(i),title:'Change '+i,state:'shown',active:true,
                media:[{file:'preview.png'},{file:'demo.mp4'}]})),
              {id:'final',title:'Integration',state:'building',blocked:'Keyboard test failed.'}
            ]
          }]})
        """)
        self.assertIn("No decisions waiting", page.text())
        self.assertIn("0 of 7 completed", page.text())
        self.assertIn("6 ready to try", page.text())
        self.assertNotIn("shared", page.text().lower())
        self.assertIn("Keyboard test failed.", page.text())
        self.assertNotIn("6 active", page.text())
        page.click('.drill')
        self.assertIn("0 of 7 completed", page.text())
        self.assertIn("6 ready to try", page.text())
        self.assertEqual(page.run("[...document.querySelectorAll('summary .state')].filter(s=>s.innerText==='Ready to try').length"), 6)
        self.assertNotIn("Shared", page.text())
        self.assertIn("Compare keyboard input.", page.text())
        self.assertNotIn("6 completed", page.text())
        self.assertEqual(page.run("document.querySelector('details img').loading"), 'lazy')
        self.assertEqual(page.run("document.querySelector('details video').preload"), 'none')
        page.click('details.more summary')
        self.assertIn('Synced', page.run("document.querySelector('details.more').innerText"))
        page.run("window.lastSync=Date.UTC(2026,2,4)/1000;Coordinator.load()")
        self.assertIn('2026', page.run("document.querySelector('details.more').innerText"))

    def test_progress_distinguishes_preview_and_completed_projects_at_a_glance(self):
        page = self.open_page((320, 720), """
          window.fetch = async () => ({ok:true,json:async()=>[
            {name:'preview',title:'Gallery',work:[{title:'Grid',state:'shown'}],decisions:[]},
            {name:'done',title:'Export',work:[{title:'Save',state:'landed',seen:true}],decisions:[]}
          ]})
        """)
        self.assertIn('Ready to try', page.text())
        self.assertIn('0 of 1 completed', page.text())
        self.assertIn('1 of 1 completed', page.text())
        self.assertEqual(page.run("[...document.querySelectorAll('.drill .state')].map(s=>s.innerText)"),
                         ['Ready to try', 'Completed'])
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
        page.click('.drill')
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_component_gallery_exercises_real_controls_without_sending(self):
        page = self.open_page((320, 740), """
          window.requests = []
          window.fetch = async path => {requests.push(path);return {ok:true,json:async()=>[]}}
        """)
        self.assertIn("No projects yet", page.text())
        self.assertNotIn("Components", page.text())
        page.navigate(page.run("new URL('components.html', location.href).href"))
        self.assertIn("Components", page.text())
        self.assertIn('1 active', page.text())
        page.click('nav button')
        page.click('.message')
        page.click('.choice label')
        page.click('.actions .primary')
        self.assertIn('Sample', page.text())
        page.click('nav button:nth-child(2)')
        page.click('[data-batch]')
        self.assertEqual(page.run("requests"), [])
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_reopened_decision_without_options_accepts_free_text(self):
        page = self.open_page(PHONE, """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Photos',name:'photos',goal:'Sync',synced:1000,work:[],
            undelivered:[{item:'D1',text:'Keep blue',action:'answer'}],
            decisions:[{id:'D1',question:'What changed?',key:'one',replies:[]}]}]})
        """)
        page.click('.message')
        self.assertIn("Not delivered", page.text())
        page.click('article .reply button')
        self.assertEqual(page.run("document.querySelector('article textarea').value"), "Keep blue")

    def test_inbox_previews_open_into_full_decisions(self):
        page = self.open_page(PHONE, """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Photos',name:'photos',goal:'Save space',synced:1000,work:[],
            decisions:[{question:'Delete originals?',key:'one',context:['Restore untested','All uploads finished'],
              options:[{label:'Delete',effect:'Removes local copies',reversible:false}],
              recommendation:'Verify the backup first',replies:[]}]}]})
        """)
        self.assertNotIn('Restore untested', page.text())
        self.assertIn('Verify the backup first', page.text())
        self.assertFalse(page.run("!!document.querySelector('article,select,details[open]')"))
        page.click('.message')
        visible = page.run("document.querySelector('article').innerText").lower()
        for text in ('restore untested', 'you may not be able to undo this.', 'removes local copies',
                     'save space', 'all uploads finished', 'verify the backup first'):
            self.assertIn(text, visible)
        self.assertFalse(page.run("[...document.querySelectorAll('aside,select:not(.snooze),details[open]')].some(e=>e.offsetWidth)"))
        self.assertFalse(page.run("document.querySelector('textarea').offsetHeight>0"))
        page.click('.actions .ask')
        self.assertTrue(page.run("document.querySelector('textarea').offsetHeight>0"))
        page.run("window.confirm=message=>{window.warned=message;return false}")
        page.click('.choice label')
        page.click('.actions .primary')
        self.assertIn("You may not be able to undo this. Send this answer?", page.run("window.warned"))
        self.assertFalse(page.run("document.querySelector('#content').inert"))

    def test_visual_choice_has_its_own_evidence_and_submit_advances_without_claiming_application(self):
        page = self.open_page(PHONE, """
          window.submissions=[]
          const first={id:'one',key:'v1',question:'Which layout?',recommendation:'Show every photo.',
            meanwhile:'Testing continues.',replies:[],media:[{file:'map.png'},{file:'grid.png'}],
            options:[{label:'Photos',effect:'Show all',recommended:true,reversible:true,image:'files/grid.png'},
                     {label:'Map',effect:'Show locations',reversible:true,image:'files/map.png'}]}
          window.fetch=async (path,request)=>{
            if (path==='/reply') {
              const action=JSON.parse(request.body)
              submissions.push(action)
              first.replies.push(action)
            }
            return {ok:true,json:async()=>[{name:'app',title:'Journal',synced:123,work:[],
              decisions:[structuredClone(first),{id:'two',key:'v2',question:'Which font?',replies:[]}]}]}
          }
        """)
        page.click('.hero button')
        self.assertIn('Testing continues.', page.text())
        self.assertIn('Recommended', page.text())
        self.assertEqual(page.run("[...document.querySelectorAll('.choice img')].map(img=>img.getAttribute('src'))"),
                         ['/media/grid.png', '/media/map.png'])
        page.click('.choice button')
        self.assertTrue(page.run("!!document.querySelector('dialog[open]')"))
        self.assertEqual(page.run("document.querySelector('.viewer-details').innerText.split('\\n')[0]"), 'Photos')
        self.assertIn('Show all', page.run("document.querySelector('.viewer-more').textContent"))
        page.click('dialog [aria-label="Close image"]')
        page.click('.choice:last-child label')
        self.assertEqual(page.run('submissions.length'), 0)
        page.click('.actions .primary')
        self.assertEqual(page.run("submissions[0]"),
                         dict(name="app", action="answer", keys=["v1"], text="Map"))
        self.assertIn('Which font?', page.text())
        page.click('.back')
        self.assertIn('Answered', page.text())
        self.assertEqual(page.run("document.querySelector('[data-queue=Handled]').innerText"), 'Applied')
        self.assertEqual(page.text().count('Applied'), 1, 'Only the filter should say Applied')

    def test_allo_throughout_on_small_phones(self):
        page = self.open_page((320, 720), """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Photos',name:'photos',goal:'Sync on Wi-Fi',synced:Date.now()/1000,work:[],
            decisions:[{question:'Delete originals after upload?',key:'d',options:[
              {label:'Keep originals',effect:'Available offline',recommended:true,reversible:true}
            ],replies:[]}]}]})
        """)
        page.click('.message')
        self.assertEqual(page.run("""document.fonts.ready.then(() => [...new Set(
            [...document.querySelectorAll('h1,h2,p,button,textarea,small,span,b,a')]
            .map(el=>getComputedStyle(el).fontFamily.split(',')[0]))])"""), ["Allo"])
        self.assertTrue(page.run("document.fonts.check('16px Allo') && document.fonts.check('700 38px Allo')"))
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_inbox_refresh_cannot_move_a_reply_to_another_question(self):
        page = self.open_page(PHONE, """
          window.items = ['First', 'Second'].map(id => ({id,key:id,question:id,options:[],replies:[]}))
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Photos',name:'photos',goal:'Save space',synced:1000,work:[],
            decisions:structuredClone(items)
          }]})
        """)
        page.click('.message')
        page.run("let t=document.querySelector('textarea');t.value='Yes';t.dispatchEvent(new Event('input',{bubbles:true}))")
        page.run("items[0].key='new-version';Coordinator.load()")
        self.assertEqual(page.run("document.querySelector('textarea').value"), "")
        page.run("items.shift();Coordinator.load()")
        self.assertFalse(page.run("!!document.querySelector('textarea')"))
        self.assertEqual(page.run("location.hash"), "#inbox")
        self.assertIn("Second", page.text())

    def test_review_pages_separate_repositories(self):
        page = self.open_page(PHONE, """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Photos',name:'photos',goal:'Sync',synced:1000,decisions:[],
            work:['App','Server'].map(repo=>({repo,key:repo,title:repo,diff:"+change",state:'done',replies:[]}))
          }]})
        """)
        page.click('.batch')
        page.click(".patch summary")
        self.assertIn("+change", page.text())
        self.assertEqual(page.run("document.querySelector('article h3').innerText"), "App")
        page.click('nav [aria-label="Next"]')
        self.assertEqual(page.run("document.querySelector('article h3').innerText"), "Server")
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))

    def test_phone_questions_batch_and_progress(self):
        page = self.open_page(PHONE, """
          window.submissions = []
          window.fetch = async (path, request) => {
            if (path==='/reply') submissions.push(JSON.parse(request.body))
            return {ok:true,json:async()=>[{
              title:'Photos',name:'photos',goal:'Sync on Wi-Fi',synced:1000,
              decisions:[{question:'Publish?',key:'d',options:[],replies:[]}],
              work:['Library','Gallery'].map(title=>({key:title,title,state:'done',replies:[],
                seen:submissions.some(s=>s.action==='seen' && s.keys.includes(title))}))
            }]}
          }
        """)
        self.assertTrue(page.run("document.body.innerText.includes('Publish?')"))
        self.assertTrue(page.run("""document.fonts.ready.then(() =>
          document.fonts.check('16px Allo') && document.fonts.check('700 18px Allo'))"""))
        self.assertFalse(page.run("!!document.querySelector('#plate, .grain, footer svg')"))
        page.click('.message')
        page.run("document.querySelector('textarea').value='Why?'; document.querySelector('.composer button').click()")
        self.assertEqual(page.run("submissions[0].action"), "question")
        page.click('.back')
        page.click('.batch')
        self.assertTrue(page.run("document.body.innerText.includes('Mark all 2 reviewed')"))
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
        self.assertFalse(page.run("document.querySelector('details.feedback').open"))
        page.run("document.querySelector('details.feedback summary').click()")
        page.run("document.querySelector('textarea').value='Try larger icons'; document.querySelector('.composer button').click()")
        self.assertEqual(page.run("submissions[1].keys"), ["Library"])
        self.assertEqual(page.run("submissions[1].action"), "feedback")
        page.run("document.querySelector('[data-batch]').click()")
        self.assertEqual(page.run("submissions[2].keys"), ["Library", "Gallery"])
        self.assertFalse(page.run("!!document.querySelector('.batch,.back')"))
        page.click('.drill')
        self.assertIn('2 of 2 completed', page.text())

    def test_private_queue_keeps_drafts_and_opens_evidence(self):
        page = self.open_page(DESKTOP, """
          window.fetch = async () => ({ok:true,json:async()=>[{
            title:'Photos',name:'photos',goal:'Save originals',synced:1000,work:[],
            decisions:['First','Second'].map(question=>({question,key:question,options:[],replies:[],
              media:[{file:'demo.png',caption:'After'},{file:'demo.mp4',caption:'Walkthrough'}]}))
          }]})
        """)
        self.assertEqual(page.run("document.querySelectorAll('.message').length"), 2)
        page.click('.message')
        self.assertIn('After', page.text())
        self.assertTrue(page.run("document.querySelector('video').controls"))
        self.assertEqual(page.run("document.querySelector('figure').offsetWidth"), page.run("document.querySelector('#content').offsetWidth"))
        page.reload()
        self.assertEqual(page.run("document.querySelector('#content h2').textContent"), "First")
        page.run("let t=document.querySelector('textarea');t.value='Explain';t.dispatchEvent(new Event('input',{bubbles:true}))")
        page.click('[aria-label="Next"]')
        self.assertEqual(page.run("document.querySelector('#content h2').textContent"), "Second")
        page.click('[aria-label="Previous"]')
        self.assertEqual(page.run("document.querySelector('textarea').value"), "Explain")
        page.run("document.querySelector('figure button').click()")
        self.assertTrue(page.run("!!document.querySelector('dialog[open]')"))
        page.click('dialog [aria-label="Zoom in"]')
        self.assertTrue(page.run("!!document.querySelector('.viewer-photo.zoomed')"))
        page.click('dialog [aria-label="Close image"]')
        self.assertFalse(page.run("!!document.querySelector('dialog[open]')"))
        page.set_viewport((320, 720))
        self.assertTrue(page.run("document.body.scrollWidth<=innerWidth"))
        page.run("new Promise(resolve=>{addEventListener('popstate',()=>resolve(true),{once:true});history.back()})")
        self.assertEqual(page.run("document.querySelectorAll('.message').length"), 2)
        page.click('.message:last-child')
        self.assertEqual(page.run("document.querySelector('#content h2').textContent"), "Second")


if __name__ == "__main__":
    unittest.main()
