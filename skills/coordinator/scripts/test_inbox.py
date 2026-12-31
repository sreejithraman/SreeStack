import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import unittest

from record_fixture import GIT_ENV, Program

SCRIPTS = Path(__file__).resolve().parent
BIN = Path(os.environ.get("COORDINATOR_BIN", SCRIPTS.parent / "bin/coordinator")).resolve()
DNS = "box.demo.ts.net"
URL = f"https://{DNS}:10443"


@unittest.skipUnless(BIN.is_file() and shutil.which("sqlite3"), "Native Coordinator and sqlite3 required")
class InboxTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.base = self.home / ".local/state/sreestack-inbox"
        self.config = self.home / ".config/sreestack/inbox-host"
        self.config.parent.mkdir(parents=True)
        self.config.write_text(DNS)
        self.env = dict(GIT_ENV, HOME=tmp.name, XDG_STATE_HOME=str(self.home / ".local/state"),
                        INBOX_LOGIN="owner", INBOX_DNS=DNS, T3CODE_CLI_PATH=str(self.home / "t3"))
        self.program = dict(title="Library", goal="Browse photos", chief="thread",
                            work=[dict(id="a", title="Gallery", state="landed"),
                                  dict(id="b", title="Search", state="done")],
                            decisions=[dict(id="d", status="open", question="Share?")])
        self.sync()
        self.db = sqlite3.connect(self.base / "inbox.sqlite")
        self.addCleanup(self.db.close)
        self.server = None

    def cli(self, *args, payload=None):
        return subprocess.run([BIN, *args], input=payload, env=self.env, timeout=15,
                              capture_output=True, text=True)

    def exchange(self, name, data, delivered):
        response = self.cli("inbox", "exchange", payload=json.dumps(dict(name=name, data=data, delivered=delivered)))
        if response.returncode:
            raise ValueError(response.stderr)
        return json.loads(response.stdout)

    def start_server(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.server = subprocess.Popen([BIN, "inbox", "serve"], env=self.env | {"INBOX_PORT": str(self.port)},
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop_server)
        for _ in range(200):
            if self.server.poll() is not None:
                self.fail("Inbox exited before it could serve")
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    return
            except ConnectionRefusedError:
                time.sleep(0.01)
        self.fail("Inbox failed to listen")

    def stop_server(self):
        self.server.terminate()
        self.server.wait(timeout=5)

    def request(self, path, payload=None, **overrides):
        if not self.server:
            self.start_server()
        headers = {"Host": DNS + ":10443", "Tailscale-User-Login": "owner",
                   "Origin": URL, "Content-Type": "application/json"} | overrides
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET" if payload is None else "POST", path,
                         None if payload is None else json.dumps(payload), headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def board(self):
        status, _, data = self.request("/board")
        self.assertEqual(status, 200)
        return json.loads(data)

    def reply(self, payload):
        status, _, _ = self.request("/reply", payload)
        if status == 409:
            raise ValueError("Reply rejected")
        self.assertEqual(status, 200)

    def submit(self, name, action, keys, text):
        self.reply(dict(name=name, action=action, keys=keys, text=text))

    def accept(self, picks):
        self.reply(dict(action="accept-recommendations", picks=picks))

    def sync(self):
        return self.exchange("project", self.program, [])

    def quick(self, label):
        return dict(id="d", status="open", weight="quick", batchable=True, question="Pick one?",
                    options=[dict(label=label, recommended=True, reversible=True, effect="Easy to undo"),
                             dict(label="Other", reversible=False, effect="Permanent")])

    def test_batch_eligibility_requires_unreserved_reversible_quick_choices(self):
        cards = [self.quick("Blue") for _ in range(11)]
        for i, card in enumerate(cards):
            card["id"] = str(i)
        cards[1]["weight"] = "judgment"
        cards[2].pop("weight")
        cards[3]["escalation"] = {"class": "grant"}
        cards[4]["options"][0]["reversible"] = False
        cards[5]["options"][0].pop("reversible")
        cards[6]["blocks"] = [dict(id="a", phase="access")]
        cards[7]["blocks"] = [dict(id="b", phase="landing")]
        cards[8]["holdsDiscoveries"] = ["finding"]
        cards[9]["options"][1]["label"] = "Blue"
        self.program["decisions"] = cards
        self.sync()
        last = self.board()[0]["decisions"][-1]
        self.submit("project", "question", [last["key"]], "Why?")
        decisions = self.board()[0]["decisions"]
        self.assertEqual([d["id"] for d in decisions if "batchChoice" in d], ["0"])
        self.assertEqual(decisions[0]["batchChoice"], 0)
        for item in decisions[1:]:
            with self.assertRaises(ValueError):
                self.accept([["project", item["key"]]])

    def test_batch_classification_preserves_pending_and_delivered_answers(self):
        cards = [self.quick("Blue"), self.quick("Red")]
        for i, card in enumerate(cards):
            card["id"] = str(i)
            del card["batchable"]
        self.program["decisions"] = cards
        self.sync()
        for d in self.board()[0]["decisions"]:
            self.submit("project", "answer", [d["key"]], "Other")
        pending, sent = self.sync()
        self.exchange("project", self.program, [sent["id"]])
        for card in cards:
            card["batchable"] = True
        self.assertEqual(self.sync(), [pending])
        for d in self.board()[0]["decisions"]:
            self.assertEqual(d["replies"], [dict(text="Other", action="answer", sent=d["id"] == "1")])
            self.assertNotIn("batchChoice", d)
            with self.assertRaises(ValueError):
                self.accept([["project", d["key"]]])

    def test_batch_is_atomic_across_projects_and_uses_current_recommendations(self):
        picks = []
        for name, label in (("project", "Blue"), ("other", "Red")):
            self.program["decisions"] = [self.quick(label)]
            self.exchange(name, self.program, [])
            page = next(p for p in self.board() if p["name"] == name)
            picks.append([name, page["decisions"][0]["key"]])
        for invalid in ([], [picks[0], picks[0]], [picks[0], ["other", "obsolete"]],
                        [picks[0], ["project", picks[1][1]]], [["bad"]]):
            with self.assertRaises(ValueError):
                self.accept(invalid)
            self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 0)
        self.accept(picks)
        with self.assertRaises(ValueError):
            self.accept(picks)
        for page in self.board():
            d = page["decisions"][0]
            self.assertNotIn("batchChoice", d)
            self.assertEqual(d["replies"], [dict(action="answer", sent=False,
                text="Blue" if page["name"] == "project" else "Red")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 2)

    def test_only_one_answer_per_version_across_tabs_and_retries(self):
        key = self.board()[0]["decisions"][0]["key"]
        self.submit("project", "answer", [key], "Grid")
        [message] = self.sync()
        self.exchange("project", self.program, [message["id"]])
        with self.assertRaises(ValueError):
            self.submit("project", "answer", [key], "List")
        self.submit("project", "answer", [key], "Grid")
        self.assertEqual(self.sync(), [])
        self.assertEqual(self.board()[0]["decisions"][0]["replies"],
                         [dict(text="Grid", action="answer", sent=True)])

    def test_batch_only_marks_seen_versions(self):
        items = self.board()[0]["work"]
        self.program["work"][0]["title"] = "New gallery"
        self.sync()
        with self.assertRaises(ValueError):
            self.submit("project", "seen", [x["key"] for x in items], "")
        self.assertEqual([x["seen"] for x in self.board()[0]["work"]], [False, False])
        self.submit("project", "seen", [items[1]["key"]], "")
        self.assertEqual([x["seen"] for x in self.board()[0]["work"]], [False, True])

    def test_reply_survives_sync_but_stale_choices_cannot_send(self):
        key = self.board()[0]["decisions"][0]["key"]
        self.submit("project", "question", [key], "Why?")
        self.submit("project", "question", [key], "Why?")
        pending = self.sync()
        self.assertEqual(len(pending), 1)
        self.assertEqual(self.exchange("project", self.program, [pending[0]["id"]]), [])
        self.program["decisions"][0]["status"] = "answered"
        self.sync()
        with self.assertRaises(ValueError):
            self.submit("project", "answer", [key], "Yes")

    def test_ack_cannot_replace_a_newer_snapshot_or_redeliver_stale_input(self):
        key = self.board()[0]["decisions"][0]["key"]
        self.submit("project", "answer", [key], "Yes")
        self.program["decisions"][0]["question"] = "New question?"
        self.assertEqual(self.sync(), [])
        self.exchange("project", None, ["old delivery"])
        page = self.board()[0]
        self.assertEqual(page["decisions"][0]["question"], "New question?")
        self.assertEqual(page["undelivered"], [{"item": "d", "text": "Yes", "action": "answer"}])

    def test_second_machine_cannot_replace_a_program(self):
        mac = dict(self.program, chief="[Ops](t3-thread://v2/mac/one)")
        self.exchange("shared", mac, [])
        self.exchange("shared", dict(mac, chief="t3-thread://v2/mac/two"), [])
        key = [p for p in self.board() if p["name"] == "shared"][0]["decisions"][0]["key"]
        self.submit("shared", "answer", [key], "Yes")
        for chief in ("t3-thread://v2/linux/one", "Claude CLI session"):
            with self.assertRaisesRegex(ValueError, "another machine"):
                self.exchange("shared", dict(self.program, title="Other", chief=chief), [])
        self.assertEqual([m["text"] for m in self.exchange("shared", mac, [])], ["Yes"])

    def test_board_stream_signals_new_snapshots_and_reserves_reply_capacity(self):
        self.assertEqual(self.request("/events", **{"Tailscale-User-Login": ""})[0], 403)
        streams = []
        for _ in range(2):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            self.addCleanup(conn.close)
            conn.request("GET", "/events", headers={"Host": DNS + ":10443", "Tailscale-User-Login": "owner"})
            stream = conn.getresponse()
            self.addCleanup(stream.close)
            self.assertEqual(stream.headers.get_content_type(), "text/event-stream")
            self.assertEqual(stream.readline(), b"retry: 3000\n")
            self.assertEqual(stream.readline(), b"data: refresh\n")
            self.assertEqual(stream.readline(), b"\n")
            streams.append(stream)
        self.assertEqual(self.request("/events")[0], 200)
        self.exchange("new", self.program, [])
        self.assertIn("new", [p["name"] for p in self.board()])
        self.assertEqual(streams[0].readline(), b"data: refresh\n")

    def test_private_http_access_video_and_origin(self):
        (self.base / "media/0123456789abcdef.mp4").write_bytes(b"movie")
        self.assertEqual(self.request("/board", **{"Tailscale-User-Login": ""})[0], 403)
        self.assertEqual(self.request("/board", Host="other.demo.ts.net:10443")[0], 403)
        self.assertEqual(self.request("/reply", {}, Origin="https://other.demo.ts.net:10443")[0], 403)
        for path, mime in (("/", "text/html"), ("/inbox.css", "text/css"), ("/components.html", "text/html"),
                           ("/inbox.js", "text/javascript")):
            status, headers, content = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get_content_type(), mime)
            self.assertTrue(content)
            self.assertIn("'self'", headers["Content-Security-Policy"].split("style-src")[1].split(";")[0])
        for retired in ("/components.js", "/gallery.js"):
            self.assertEqual(self.request(retired)[0], 404)
        for name in ("Allo-Regular", "Allo-Bold"):
            _, headers, body = self.request("/type/" + name + ".woff2")
            self.assertEqual(headers.get_content_type(), "font/woff2")
            self.assertEqual(body[:4], b"wOF2")
        status, _, body = self.request("/media/0123456789abcdef.mp4", Range="bytes=1-2")
        self.assertEqual((status, body), (206, b"ov"))

    def test_timeout_keeps_other_owners_live(self):
        folder = self.home / ".local/state/coordinator/programs/project/record"
        folder.mkdir(parents=True)
        self.program.update(hosting=URL, work=[
            dict(id=str(i), state="building", owner=dict(session="t3-thread://v2/env/"+agent))
            for i, agent in enumerate(["first", "second"])])
        Program(folder).write(self.program, "2026-12-26T11:00:00Z")
        cli = self.home / "t3"
        cli.write_text("""#!/bin/sh
if mkdir "$HOME/first" 2>/dev/null; then exec sleep 4; fi
echo '{"thread":{"threadId":"'"$6"'","status":"running","link":"https://app.t3.codes/threads/env/'"$6"'"}}'
""")
        cli.chmod(0o700)
        result = self.cli("inbox-sync", "--local", DNS)
        self.assertEqual(result.returncode, 0, result.stderr)
        agents = [w["activity"] for w in self.board()[0]["work"]]
        self.assertEqual(sum(bool(a.get("stale")) for a in agents), 1)
        self.assertEqual(sum(a.get("state") == "running" for a in agents), 1)
        self.assertNotEqual(agents[0]["alias"], agents[1]["alias"])

    def test_lineage_survives_completion_and_missing_observations_only_for_same_agent(self):
        folder = self.home / ".local/state/coordinator/programs/project/record"
        folder.mkdir(parents=True)
        parent = dict(id="p", state="done", owner=dict(session="t3-thread://v2/env/parent"))
        child = dict(id="c", state="building", owner=dict(session="t3-thread://v2/env/child"))
        self.program.update(hosting=URL, work=[parent,child])
        record = Program(folder)
        record.write(self.program, "2026-12-26T11:00:00Z")
        cli = self.home / "t3"
        cli.write_text('#!/bin/sh\necho "$OBSERVATION"\n')
        cli.chmod(0o700)
        def refresh():
            result = self.cli("inbox-sync", "--local", DNS)
            self.assertEqual(result.returncode, 0, result.stderr)
            return [w["activity"] for w in self.board()[0]["work"]]
        self.env["OBSERVATION"] = json.dumps(dict(thread=dict(threadId="child",parentThreadId="parent", relationshipToParent="subagent",
            link="t3-thread://v2/env/child",status="running",pendingRequestCount=2)))
        observation = json.loads(self.env["OBSERVATION"])
        observation["thread"]["relationshipToParent"] = "fork"
        self.env["OBSERVATION"] = json.dumps(observation)
        self.assertNotIn("parentAlias",refresh()[1])
        observation["thread"]["delegatedFrom"] = dict(environmentId="remote",threadId="parent")
        self.env["OBSERVATION"] = json.dumps(observation)
        remote = refresh()[1]["parentAlias"]
        del observation["thread"]["delegatedFrom"]
        observation["thread"]["relationshipToParent"] = "subagent"
        self.env["OBSERVATION"] = json.dumps(observation)
        root, current = refresh()
        self.assertNotEqual(remote,root["alias"])
        self.assertEqual(current["parentAlias"],root["alias"])
        self.env["OBSERVATION"] = ""
        stale = refresh()[1]
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["parentAlias"], root["alias"])
        self.assertNotIn("approvals",stale)
        child["state"]="done"
        record.write(self.program, "2026-12-26T11:00:00Z")
        self.assertEqual(refresh()[1]["parentAlias"], root["alias"])
        child["owner"]["session"]="t3-thread://v2/env/another"
        record.write(self.program, "2026-12-26T11:00:00Z")
        self.assertNotIn("parentAlias",refresh()[1])

    def test_wrapped_thread_navigation_excludes_view_metadata(self):
        folder = self.home / ".local/state/coordinator/programs/project/record"
        folder.mkdir(parents=True)
        link = "https://app.t3.codes/threads/env/thread%3Aone"
        self.program.update(hosting=URL,chief="[Ops](t3-thread://v2/env/thread:one?view=1)")
        self.program["work"][0]["owner"] = dict(session=f"<{link}?view=1>")
        Program(folder).write(self.program, "2026-12-26T11:00:00Z")
        result = self.cli("inbox-sync","--local",DNS)
        self.assertEqual(result.returncode,0,result.stderr)
        page = self.board()[0]
        self.assertEqual(page["thread"],link)
        self.assertEqual(page["work"][0]["activity"]["thread"],link)

    def test_sync_observes_each_active_agent_once_without_invalidating_feedback(self):
        folder = self.home / ".local/state/coordinator/programs/project/record"
        folder.mkdir(parents=True)
        owner = dict(session="t3-thread://v2/env/private")
        self.program.update(hosting=URL, work=[dict(id=key, state=state, owner=owner)
                                               for key, state in (("a", "building"), ("b", "ready"), ("c", "done"))])
        Program(folder).write(self.program, "2026-12-26T11:00:00Z")
        cli = self.home / "t3"
        cli.write_text("""#!/bin/sh
set -eu
test "$*" = "thread show --json --messages 0 private" || exit 1
echo read >> "$HOME/reads"
echo "$OBSERVATION"
""")
        cli.chmod(0o700)

        def refresh(status):
            self.env["OBSERVATION"] = json.dumps(dict(thread=dict(
                link="https://app.t3.codes/threads/env/private", threadId="private", status=status,
                model="test-model", title="hidden title", parentThreadId="parent", relationshipToParent="subagent", pendingRequestCount=2 if status == "running" else 0)))
            result = self.cli("inbox-sync", "--local", DNS)
            self.assertEqual(result.returncode, 0, result.stderr)
            rows = self.board()[0]["work"]
            self.assertNotIn("hidden title", json.dumps(rows))
            self.assertEqual(rows[0]["activity"]["thread"], "https://app.t3.codes/threads/env/private")
            self.assertEqual(len(rows[0]["activity"]["parentAlias"]), 64)
            self.assertNotIn("parentThreadId", json.dumps(rows))
            return rows

        a, b, c = refresh("running")
        self.assertEqual(a["activity"], b["activity"])
        self.assertEqual(a["activity"]["model"], "test-model")
        self.assertEqual(a["activity"]["approvals"], 2)
        self.assertNotIn("state", c["activity"])
        self.assertEqual(c["activity"]["alias"], a["activity"]["alias"])
        self.assertNotIn("stale", c["activity"])
        self.assertNotIn("costUsd", a["activity"])
        self.submit("project", "feedback", [a["key"]], "Please revise")
        changed = refresh("idle")[0]
        self.assertEqual(changed["activity"]["state"], "idle")
        self.assertNotIn("approvals", changed["activity"])
        self.assertEqual(changed["key"], a["key"])
        self.assertEqual(changed["replies"][0]["text"], "Please revise")
        self.assertEqual((self.home / "reads").read_text().splitlines(), ["read", "read"])

    def test_private_logo_is_committed_content_and_keeps_work_versions(self):
        state = self.home / ".local/state/coordinator/programs/project/record/program.json"

        def run(command, *args):
            result = self.cli(command, "--state", str(state), *args)
            self.assertEqual(result.returncode, 0, result.stderr)

        def snapshot():
            result = self.cli("inbox-sync", "--local", DNS)
            self.assertEqual(result.returncode, 0, result.stderr)
            return self.board()[0]

        run("init", "--title", "Library", "--goal", "Browse", "--request", "Browse",
            "--chief", "thread", "--hosting", URL)
        run("work", "--id", "a", "--add", "--title", "Search", "--repo", "library", "--finish-line", "try")
        initial = snapshot()
        self.assertNotIn("logo", initial)
        image = self.home / "private-name.PNG"
        image.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
                                       "0000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"))
        name = hashlib.sha256(image.read_bytes()).hexdigest()[:16] + ".png"
        run("logo", "--image", str(image))
        self.assertEqual(json.loads(state.read_text())["logo"], "files/" + name)
        Program(state.parent, init=False).git("cat-file", "-e", "HEAD:files/" + name)
        current = snapshot()
        self.assertEqual(current["logo"], name)
        self.assertNotIn(image.name, json.dumps(current))
        self.assertEqual(self.request("/media/" + name)[2], image.read_bytes())
        self.assertEqual(current["work"][0]["key"], initial["work"][0]["key"])
        asset = state.parent / "files" / name
        run("validate", "--pictures")
        asset.write_bytes(b"changed")
        self.assertNotEqual(self.cli("validate", "--state", str(state), "--pictures").returncode, 0)
        self.assertNotIn("logo", snapshot())
        asset.unlink()
        self.assertNotEqual(self.cli("validate", "--state", str(state), "--pictures").returncode, 0)
        self.assertNotIn("logo", snapshot())
        run("logo", "--clear")
        self.assertNotIn("logo", json.loads(state.read_text()))
        self.assertNotIn("logo", snapshot())
        image.write_bytes(b"not an image")
        for bad in ("https://example.org/image.png", "../image.png", str(image.with_suffix(".svg")), str(image)):
            self.assertNotEqual(self.cli("logo", "--state", str(state), "--image", bad).returncode, 0)
        self.assertNotIn("logo", json.loads(state.read_text()))

    def test_board_omits_invalid_logo_paths(self):
        for name in ("../0123456789abcdef.png", "https://example.org/icon.png", "0123456789abcdef.mp4"):
            self.program["logo"] = name
            self.sync()
            self.assertNotIn("logo", self.board()[0])

    def test_sync_uses_committed_chief_and_deduplicates_ack_retry(self):
        t3 = self.home / "t3"
        t3.write_text("""#!/bin/sh
set -eu
case "$2" in
show) echo "{\\"thread\\":{\\"pendingRequestCount\\":$PENDING}}" ;;
send) echo "$4" >> "$HOME/targets"; cat >"$HOME/notice" ;;
*) exit 1 ;;
esac
""")
        t3.chmod(0o700)
        folder = self.home / ".local/state/coordinator/programs/project/record"
        folder.mkdir(parents=True)
        visuals = folder.parent / "visuals/work/a"
        visuals.mkdir(parents=True)
        image = visuals / "after.JPG"
        image.write_bytes(b"picture")
        (visuals / "inbox-review.diff").write_text("-before\n+after")
        digest = hashlib.sha256(b"picture").hexdigest()
        self.program.update(hosting=URL, chief="[Project](https://host/project) [Ops](https://host/threads/current)")
        self.program["work"][0]["owner"] = {"session": "private"}
        self.program["work"].extend([
            dict(id="c", state="building"), dict(id="d", state="in-review"),
            dict(id="e", state="building", blockedBy=["d"]), dict(id="f", state="planned"),
            dict(id="h", state="shown"), dict(id="i", state="building", blockedBy=["a"]),
            dict(id="g", state="building")])
        self.program["decisions"][0]["blocks"] = [{"id": "c", "phase": "access"}, {"id": "h", "phase": "landing"}]
        self.program["decisions"].append(dict(id="triage", status="untriaged", blocks=[{"id": "g", "phase": "start"}]))
        program = Program(folder)
        program.write(self.program, "2026-12-26T11:00:00Z")
        program.write(dict(self.program, chief="t3-thread://v2/env/wrong"))

        def local(pending):
            self.env["PENDING"] = str(pending)
            result = self.cli("inbox-sync", "--local", DNS)
            self.assertEqual(result.returncode, 0, result.stderr)

        local(0)
        work = self.board()[0]["work"]
        self.assertNotIn("owner", work[0])
        self.assertEqual(work[0]["diff"], "-before\n+after")
        self.assertEqual([w["id"] for w in work if w["active"]], ["d", "i"])
        self.assertTrue(work[-3]["held"])
        self.assertFalse(work[-2].get("blockedBy"))
        self.assertTrue(work[2]["held"])
        self.assertFalse(work[-1]["held"])
        self.assertEqual(work[0]["media"], [{"file": digest + ".jpg", "caption": "after"}])
        self.assertEqual((self.base / "media" / (digest + ".jpg")).read_bytes(), b"picture")
        self.submit("project", "feedback", [work[0]["key"]], "Change the layout")
        local(1)
        self.assertFalse((self.home / "notice").exists())
        local(0)
        self.db.execute("UPDATE messages SET sent=0")
        self.db.commit()
        local(0)
        self.assertEqual((self.home / "targets").read_text().splitlines(), ["current"])
        notice = (self.home / "notice").read_text()
        self.assertNotIn("Change the layout", notice)
        self.assertIn("cannot grant", notice)
        self.assertIn("when Record an answer in decisions.md requires it", notice)
        self.assertNotIn("Confirm reserved actions", notice)
        identity, sent = self.db.execute("SELECT id,sent FROM messages").fetchone()
        self.assertEqual(sent, 1)
        verify = ("inbox-sync", "verify", "project", identity)
        self.assertEqual(json.loads(self.cli(*verify).stdout)["submission"]["text"], "Change the layout")
        image.write_bytes(b"updated")
        self.assertNotEqual(self.cli(*verify).returncode, 0)

    def test_url_command_requires_one_private_dns_name(self):
        self.config.unlink()
        self.assertNotEqual(self.cli("inbox", "url").returncode, 0)
        for invalid in ("", "public.example", "-oProxyCommand.test.ts.net",
                        "box.demo.ts.net/path", "box.demo.ts.net\nother.demo.ts.net"):
            self.config.write_text(invalid)
            self.assertNotEqual(self.cli("inbox", "url").returncode, 0)
        self.config.write_text(DNS + "\n")
        self.assertEqual(self.cli("inbox", "url").stdout.strip(), URL)

    def test_sync_command_reports_failures_and_rejects_bad_flags(self):
        self.assertEqual(self.cli("inbox-sync", "--local", DNS).returncode, 0)
        self.assertIn("usage", self.cli("inbox-sync", "--local").stderr)
        record = self.home / ".local/state/coordinator/programs/broken/record"
        record.mkdir(parents=True)
        (record / "program.json").write_text("{}")
        result = self.cli("inbox-sync", "--local", DNS)
        self.assertEqual(result.returncode, 1)
        self.assertIn("broken", result.stderr)

    def test_decision_history_excludes_internal_notes_and_stale_picks(self):
        self.program.update(hosting=URL, chief="t3-thread://v2/env/current")
        folder = self.home / ".local/state/coordinator/programs/project/record"
        folder.mkdir(parents=True)
        self.program["decisions"].append(dict(id="q", question="Color?", status="open"))
        program = Program(folder)

        def publish():
            program.write(self.program, "2026-12-26T11:00:00Z")
            result = self.cli("inbox-sync", "--local", DNS)
            self.assertEqual(result.returncode, 0, result.stderr)
            return self.board()[0]

        key, old_key = [d["key"] for d in publish()["decisions"]]
        self.assertFalse((folder.parent / "inbox-receipts").exists())
        self.program["decisions"].pop()
        self.program["decisions"].extend([
            dict(id="b", status="bounced", question="Premature?"),
            dict(id="q", question="Color?", date="2026-12-26T11:00:00Z", status="answered",
                 answer="Blue", applied=False, answerSource="private thread"),
            dict(id="r", question="Delay?", date="2026-12-26T12:00:00Z", status="resolved",
                 answer="No", basis="internal notes")])
        page = publish()
        self.assertEqual([d["key"] for d in page["decisions"]], [key])
        user, agent = page["history"]
        self.assertEqual((user["answer"], user["applied"]), ("Blue", False))
        self.assertEqual((agent["answer"], agent["applied"]), ("No", True))
        self.assertIn("Reopen this decision.", agent["reopen"])
        self.assertIn("(revision ", agent["reopen"])
        self.assertNotIn("answerSource", user)
        self.assertNotIn("basis", agent)
        self.assertNotIn("key", user)
        with self.assertRaises(ValueError):
            self.submit("project", "answer", [old_key], "Red")

    def test_batch_eligibility_depends_on_current_opt_in(self):
        card = self.quick("Blue")
        del card["batchable"]
        self.program["decisions"] = [card]
        self.sync()
        unclassified = self.board()[0]["decisions"][0]
        self.assertNotIn("batchChoice", unclassified)
        pick = [["project", unclassified["key"]]]
        with self.assertRaises(ValueError):
            self.accept(pick)
        card["batchable"] = True
        self.sync()
        eligible = self.board()[0]["decisions"][0]
        self.assertEqual(eligible["key"], unclassified["key"])
        self.assertEqual(eligible["batchChoice"], 0)
        card.update(status="bounced", hold=True)
        self.sync()
        self.assertEqual(self.board()[0]["decisions"], [])
        with self.assertRaises(ValueError):
            self.accept(pick)


class DestinationTest(unittest.TestCase):
    @unittest.skipUnless(BIN.is_file(), "Native Coordinator required")
    def test_native_sync_installer_only_enables_jobs_after_server_success(self):
        import plistlib
        import sys

        with tempfile.TemporaryDirectory(prefix="sync % & ") as temp:
            home = Path(temp)
            config = home / ".config/sreestack/inbox-host"
            config.parent.mkdir(parents=True)
            config.write_text(DNS)
            native = BIN.with_name("coordinator-native")
            env = dict(HOME=temp, PATH=temp, COORDINATOR_ROOT=str(BIN.parent.parent))
            command = [native, "inbox-agent", "install", "--linux-binary", str(native)]

            def stub(name, script):
                path = home / name
                path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
                path.chmod(0o700)

            def install():
                return subprocess.run(command, env=env, capture_output=True, text=True)

            mac = sys.platform == "darwin"
            if not mac:
                self.assertIn("No T3 CLI", install().stderr)
            stub("t3", "exit 0")
            stub("tailscale", """echo '{"Self":{"DNSName":"box.demo.ts.net."}}'""")
            stub("id", "echo 501")
            stub("launchctl" if mac else "systemctl", 'echo "$@" >> "$HOME/calls"')
            stub("bash", "echo 'server refused' >&2; exit 1")
            self.assertIn("server refused", install().stderr)
            self.assertFalse((home / "calls").exists())
            stub("bash", "exit 0")
            result = install()
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = (home / "calls").read_text()
            if mac:
                job = plistlib.loads((home / "Library/LaunchAgents/local.sreestack.inbox.plist").read_bytes())
                self.assertEqual(job["ProgramArguments"][1:], ["inbox-sync", "--local", DNS])
                self.assertEqual(job["StartInterval"], 60)
                self.assertIn("bootstrap gui/501", calls)
            else:
                units = home / ".config/systemd/user"
                service = (units / "sreestack-inbox-sync.service").read_text()
                self.assertIn(temp.replace("%", "%%"), service)
                self.assertIn('"inbox-sync" "--local" "box.demo.ts.net"', service)
                self.assertIn("OnUnitActiveSec=60", (units / "sreestack-inbox-sync.timer").read_text())
                self.assertIn("restart sreestack-inbox-sync.timer", calls)

    def test_install_on_the_inbox_host_uses_no_ssh(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            config = home / ".config/sreestack/inbox-host"
            config.parent.mkdir(parents=True)
            config.write_text("box.demo.ts.net")
            tools = {
                "tailscale": """case "$1 $2" in
                "status --json") echo "$IDENTITY" ;;
                "serve status") echo '{}' ;;
                *) echo "$@" >> "$HOME/calls" ;; esac""",
                "ssh": 'echo ssh >> "$HOME/calls"; exit 1',
                "scp": 'echo scp >> "$HOME/calls"; exit 1',
                "systemctl": 'echo systemctl "$@" >> "$HOME/calls"',
                "sqlite3": "exit 0", "coordinator-native": "exit 0", "loginctl": "exit 0", "curl": "exit 0", "sleep": "exit 0",
            }
            for name, script in tools.items():
                path = home / name
                path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
                path.chmod(0o700)
            env = dict(os.environ, HOME=temp, PATH=temp + os.pathsep + os.environ["PATH"], USER="owner",
                       IDENTITY=json.dumps({"User": {"1": {"LoginName": "owner@example.test"}},
                                            "Self": {"UserID": 1, "DNSName": "box.demo.ts.net."}}))
            result = subprocess.run(["bash", SCRIPTS / "install_inbox.sh", home / "coordinator-native"],
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = (home / "calls").read_text().splitlines()
            self.assertFalse({"ssh", "scp"} & set(calls))
            self.assertIn("systemctl --user restart sreestack-inbox", calls)
            base = home / ".local/state/sreestack-inbox"
            self.assertTrue((base / "coordinator").is_symlink())
            release = (base / "coordinator").resolve().parent
            self.assertTrue((release / "type/Allo-Bold.woff2").is_file())
            unit = home / ".config/systemd/user/sreestack-inbox.service"
            installed = unit.read_text()
            self.assertIn(release.name, installed)
            self.assertIn(f"WorkingDirectory=%h/.local/state/sreestack-inbox/{release.name}", installed)
            self.assertIn("/coordinator inbox serve", installed)

            (home / "curl").write_text("#!/bin/sh\nexit 1\n")
            result = subprocess.run(["bash", SCRIPTS / "install_inbox.sh", home / "coordinator-native"],
                                    env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(unit.read_text(), installed)
            self.assertEqual((base / "coordinator").resolve().parent, release)

    def test_install_rejects_unsafe_routes_before_upload(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            config = home / ".config/sreestack/inbox-host"
            config.parent.mkdir(parents=True)
            config.write_text("box.demo.ts.net")
            tools = {
                "tailscale": """if [ "$1" = status ]; then
                    echo '{"User":{"1":{"LoginName":"owner@example.test"}},"Self":{"UserID":1}}'
                else echo "$CONFIG"; fi""",
                "ssh": """shift 3
                if [ "$1 $2" = "tailscale status" ]; then echo "$IDENTITY"
                elif [ "$1 $2" = "tailscale serve" ]; then echo "$CONFIG"
                else touch "$HOME/mutated"; exit 1; fi""",
                "scp": 'touch "$HOME/mutated"; exit 1',
            }
            for name, script in tools.items():
                path = home / name
                path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
                path.chmod(0o700)
            for peer, status, reason in (
                ("other", {}, "does not match"),
                ("box", {"AllowFunnel": {"box.demo.ts.net:10443": True}}, "Public route refused"),
                ("box", {"TCP": {"10443": {}}}, "already in use"),
            ):
                env = dict(os.environ, HOME=temp, PATH=temp + os.pathsep + os.environ["PATH"],
                           IDENTITY=json.dumps({"Self": {"DNSName": peer + ".demo.ts.net"}}),
                           CONFIG=json.dumps(status))
                result = subprocess.run(["bash", SCRIPTS / "install_inbox.sh", home / "coordinator-native"],
                                        env=env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertFalse((home / "mutated").exists())
