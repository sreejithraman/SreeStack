import json
import sqlite3
import unittest

import inbox


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.program = dict(title="Library", goal="Browse photos", chief="thread",
                            work=[dict(id="a", title="Gallery", state="landed"),
                                  dict(id="b", title="Search", state="done")],
                            decisions=[dict(id="d", status="open", question="Share?")])
        self.sync()

    def sync(self):
        return inbox.exchange(self.db, "project", self.program, [])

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
        last = inbox.board(self.db)[0]["decisions"][-1]
        inbox.submit(self.db, "project", "question", [last["key"]], "Why?")
        decisions = inbox.board(self.db)[0]["decisions"]
        self.assertEqual([d["id"] for d in decisions if "batchChoice" in d], ["0"])
        self.assertEqual(decisions[0]["batchChoice"], 0)
        for item in decisions[1:]:
            with self.assertRaises(ValueError):
                inbox.accept_recommendations(self.db, [["project", item["key"]]])

    def test_batch_requires_coordinator_opt_in_for_this_opening_and_grant(self):
        import record
        from render_dashboard import revision, validate
        from test_render_dashboard import example, decision

        state = example()
        card = decision(state, "W1-D2")
        card["options"][0]["reversible"] = True
        validate(state)
        self.program["decisions"] = [card]

        def latest():
            self.sync()
            return inbox.board(self.db)[0]["decisions"][0]

        unclassified = latest()
        version = revision(card)
        self.assertNotIn("batchChoice", unclassified)
        with self.assertRaises(ValueError):
            inbox.accept_recommendations(self.db, [["project", unclassified["key"]]])
        card["batchable"] = True
        card["options"][0]["reversible"] = False
        with self.assertRaisesRegex(ValueError, "batchable"):
            validate(state)
        card["options"][0]["reversible"] = True
        card["options"][1]["label"] = "Three attempts"
        with self.assertRaisesRegex(ValueError, "batchable"):
            validate(state)
        card["options"][1]["label"] = "Five attempts"
        validate(state)
        eligible = latest()
        self.assertEqual(eligible["batchChoice"], 0)
        self.assertEqual(eligible["key"], unclassified["key"])
        self.assertEqual(revision(card), version)
        record.update_grant(state, "2026-12-28", source="User", user_rule="Require individual review")
        self.assertNotIn("batchChoice", latest())
        with self.assertRaises(ValueError):
            inbox.accept_recommendations(self.db, [["project", eligible["key"]]])
        card.update(batchable=True, status="answered", answer="Three", answerSource="User")
        record.reopen_decision(state, "2026-12-29", card["id"], "Reconsider")
        reopened = latest()
        self.assertNotIn("batchChoice", reopened)
        self.assertNotEqual(reopened["key"], eligible["key"])

    def test_returning_a_batch_pick_for_revision_keeps_the_hold(self):
        from record import bounce_decision
        from render_dashboard import blocking_decisions, validate
        from test_render_dashboard import example, decision

        state = example()
        card = decision(state, "W1-D2")
        card.update(batchable=True, blocks=[dict(id="W1", phase="proof")])
        card["options"][0]["reversible"] = True
        validate(state)
        self.program["decisions"] = [card]
        self.sync()
        pick = inbox.board(self.db)[0]["decisions"][0]
        self.assertEqual(pick["batchChoice"], 0)

        bounce_decision(state, "2026-12-29T12:00:00Z", card["id"], "Check the retry limit", hold=True)
        validate(state)
        self.assertNotIn("batchable", card)
        self.assertIn(card["id"], blocking_decisions(state, "W1", {"proof"}))
        self.sync()
        self.assertEqual(inbox.board(self.db)[0]["decisions"], [])
        with self.assertRaises(ValueError):
            inbox.accept_recommendations(self.db, [["project", pick["key"]]])

    def test_batch_classification_preserves_pending_and_delivered_answers(self):
        cards = [self.quick("Blue"), self.quick("Red")]
        for i, card in enumerate(cards):
            card["id"] = str(i)
            del card["batchable"]
        self.program["decisions"] = cards
        self.sync()
        for d in inbox.board(self.db)[0]["decisions"]:
            inbox.submit(self.db, "project", "answer", [d["key"]], "Other")
        pending, sent = self.sync()
        inbox.exchange(self.db, "project", self.program, [sent["id"]])
        for card in cards:
            card["batchable"] = True
        self.assertEqual(self.sync(), [pending])
        for d in inbox.board(self.db)[0]["decisions"]:
            self.assertEqual(d["replies"], [dict(text="Other", action="answer", sent=d["id"] == "1")])
            self.assertNotIn("batchChoice", d)
            with self.assertRaises(ValueError):
                inbox.accept_recommendations(self.db, [["project", d["key"]]])

    def test_batch_is_atomic_across_projects_and_uses_current_recommendations(self):
        picks = []
        for name, label in (("project", "Blue"), ("other", "Red")):
            self.program["decisions"] = [self.quick(label)]
            inbox.exchange(self.db, name, self.program, [])
            page = next(p for p in inbox.board(self.db) if p["name"] == name)
            picks.append([name, page["decisions"][0]["key"]])
        for invalid in ([], [picks[0], picks[0]], [picks[0], ["other", "obsolete"]],
                        [picks[0], ["project", picks[1][1]]], [["bad"]]):
            with self.assertRaises(ValueError):
                inbox.accept_recommendations(self.db, invalid)
            self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 0)
        inbox.accept_recommendations(self.db, picks)
        with self.assertRaises(ValueError):
            inbox.accept_recommendations(self.db, picks)
        for page in inbox.board(self.db):
            d = page["decisions"][0]
            self.assertNotIn("batchChoice", d)
            self.assertEqual(d["replies"], [dict(action="answer", sent=False,
                text="Blue" if page["name"] == "project" else "Red")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 2)

    def test_only_one_answer_per_version_across_tabs_and_retries(self):
        key = inbox.board(self.db)[0]["decisions"][0]["key"]
        inbox.submit(self.db, "project", "answer", [key], "Grid")
        [message] = self.sync()
        inbox.exchange(self.db, "project", self.program, [message["id"]])
        with self.assertRaises(ValueError):
            inbox.submit(self.db, "project", "answer", [key], "List")
        inbox.submit(self.db, "project", "answer", [key], "Grid")
        self.assertEqual(self.sync(), [])
        self.assertEqual(inbox.board(self.db)[0]["decisions"][0]["replies"],
                         [dict(text="Grid", action="answer", sent=True)])

    def test_settled_answers_are_read_only_and_do_not_change_open_reply_keys(self):
        import inbox_sync
        from pathlib import Path
        import tempfile
        from test_render_dashboard import Program

        with tempfile.TemporaryDirectory() as temp:
            record = Program(Path(temp))
            target = inbox.Destination("box.demo.ts.net")
            self.program["hosting"] = target.url
            self.program["decisions"].append(dict(id="q", question="Color?", status="open"))
            record.write(self.program, "2026-12-26T12:00:00Z")
            data, _ = inbox_sync.snapshot(Path(temp), target)
            inbox.exchange(self.db, "project", data, [])
            key = inbox.board(self.db)[0]["decisions"][0]["key"]
            old_key = inbox.board(self.db)[0]["decisions"][1]["key"]
            self.program["decisions"].pop()
            self.program["decisions"].extend([
                dict(id="b", status="bounced", question="Premature?"),
                dict(id="q", question="Color?", date="2026-12-26T11:00:00Z", status="answered",
                     answer="Blue", applied=False, answerSource="private thread"),
                dict(id="r", question="Delay?", date="2026-12-26T12:00:00Z", status="resolved",
                     answer="No", basis="internal notes")])
            record.write(self.program, "2026-12-26T12:00:00Z")
            data, _ = inbox_sync.snapshot(Path(temp), target)
            inbox.exchange(self.db, "project", data, [])
            page = inbox.board(self.db)[0]
            self.assertEqual([d["key"] for d in page["decisions"]], [key])
            user, agent = page["history"]
            self.assertEqual((user["answer"], user["applied"]), ("Blue", False))
            self.assertEqual((agent["answer"], agent["applied"]), ("No", True))
            from render_dashboard import revision
            self.assertIn("Reopen this decision.", agent["reopen"])
            self.assertIn(f'(revision {revision(self.program["decisions"][-1])})', agent["reopen"])
            self.assertNotIn("answerSource", user)
            self.assertNotIn("basis", agent)
            self.assertNotIn("key", user)
            with self.assertRaises(ValueError):
                inbox.submit(self.db, "project", "answer", [old_key], "Red")

    def test_batch_only_marks_seen_versions(self):
        items = inbox.board(self.db)[0]["work"]
        self.program["work"][0]["title"] = "New gallery"
        self.sync()
        inbox.submit(self.db, "project", "seen", [x["key"] for x in items], "")
        self.assertEqual([x["seen"] for x in inbox.board(self.db)[0]["work"]], [False, True])

    def test_reply_survives_sync_but_stale_choices_cannot_send(self):
        key = inbox.board(self.db)[0]["decisions"][0]["key"]
        inbox.submit(self.db, "project", "question", [key], "Why?")
        inbox.submit(self.db, "project", "question", [key], "Why?")
        pending = self.sync()
        self.assertEqual(len(pending), 1)
        self.assertEqual(inbox.exchange(self.db, "project", self.program, [pending[0]["id"]]), [])
        self.program["decisions"][0]["status"] = "answered"
        self.sync()
        with self.assertRaises(ValueError):
            inbox.submit(self.db, "project", "answer", [key], "Yes")

    def test_ack_cannot_replace_a_newer_snapshot_or_redeliver_stale_input(self):
        key = inbox.board(self.db)[0]["decisions"][0]["key"]
        inbox.submit(self.db, "project", "answer", [key], "Yes")
        self.program["decisions"][0]["question"] = "New question?"
        self.assertEqual(self.sync(), [])
        inbox.exchange(self.db, "project", None, ["old delivery"])
        page = inbox.board(self.db)[0]
        self.assertEqual(page["decisions"][0]["question"], "New question?")
        self.assertEqual(page["undelivered"], [{"item": "d", "text": "Yes", "action": "answer"}])

    def test_second_machine_cannot_replace_a_program(self):
        mac = dict(self.program, chief="[Ops](t3-thread://v2/mac/one)")
        inbox.exchange(self.db, "shared", mac, [])
        inbox.exchange(self.db, "shared", dict(mac, chief="t3-thread://v2/mac/two"), [])
        key = [p for p in inbox.board(self.db) if p["name"] == "shared"][0]["decisions"][0]["key"]
        inbox.submit(self.db, "shared", "answer", [key], "Yes")
        for chief in ("t3-thread://v2/linux/one", "Claude CLI session"):
            with self.assertRaisesRegex(ValueError, "another machine"):
                inbox.exchange(self.db, "shared", dict(self.program, title="Other", chief=chief), [])
        self.assertEqual([m["text"] for m in inbox.exchange(self.db, "shared", mac, [])], ["Yes"])

    def test_unrelated_pending_input_and_stale_keys_stop_delivery(self):
        import inbox_sync
        from unittest.mock import Mock
        send = Mock()
        key = inbox.board(self.db)[0]["decisions"][0]["key"]
        msg = dict(key=key, action="answer", text="Yes", item="d", id="request")
        self.assertFalse(inbox_sync.deliver(self.program, msg, {"pendingRequestCount": 1}, send))
        self.program["decisions"][0]["status"] = "answered"
        self.assertFalse(inbox_sync.deliver(self.program, msg, {"pendingRequestCount": 0}, send))
        send.assert_not_called()

    def test_private_http_access_video_and_origin(self):
        import http.client
        import os
        from pathlib import Path
        import tempfile
        import threading
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder, patch.object(inbox, "HOME", Path(folder)), \
                patch.dict(os.environ, INBOX_LOGIN="owner"), \
                inbox.ThreadingHTTPServer(("127.0.0.1", 0), inbox.Handler) as server:
            server.destination = inbox.Destination("box.demo.ts.net")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                media = inbox.HOME / "media"
                media.mkdir()
                (media / "0123456789abcdef.mp4").write_bytes(b"movie")
                conn = http.client.HTTPConnection(*server.server_address)
                headers = {"Host": "box.demo.ts.net:10443"}
                conn.request("GET", "/board", headers=headers)
                self.assertEqual(conn.getresponse().status, 403)
                headers["Tailscale-User-Login"] = "owner"
                conn.request("GET", "/board", headers=dict(headers, Host="other.demo.ts.net:10443"))
                self.assertEqual(conn.getresponse().status, 403)
                for path, mime in (("/", "text/html"), ("/inbox.css", "text/css"),
                                   ("/components.html", "text/html"), ("/components.js", "text/javascript"),
                                   ("/gallery.js", "text/javascript"), ("/inbox.js", "text/javascript")):
                    conn.request("GET", path, headers=headers)
                    asset = conn.getresponse()
                    self.assertEqual(asset.status, 200, path)
                    self.assertEqual(asset.getheader("Content-Type").split(";")[0], mime)
                    self.assertTrue(asset.read())
                    self.assertIn("'self'", asset.getheader("Content-Security-Policy").split("style-src")[1].split(";")[0])
                for name in ("Allo-Regular", "Allo-Bold"):
                    conn.request("GET", "/type/" + name + ".woff2", headers=headers)
                    response = conn.getresponse()
                    self.assertEqual(response.getheader("Content-Type"), "font/woff2")
                    self.assertEqual(response.read()[:4], b"wOF2")
                conn.request("POST", "/reply", "{}", headers)
                self.assertEqual(conn.getresponse().status, 403)
                conn.request("GET", "/media/0123456789abcdef.mp4", headers=dict(headers, Range="bytes=1-2"))
                res = conn.getresponse()
                self.assertEqual((res.status, res.read()), (206, b"ov"))
                db = inbox.database()
                self.addCleanup(db.close)
                self.program["decisions"] = [self.quick("Blue")]
                inbox.exchange(db, "project", self.program, [])
                conn.request("GET", "/board", headers=headers)
                decision = json.loads(conn.getresponse().read())[0]["decisions"][0]
                self.assertEqual(decision["batchChoice"], 0)
                payload = json.dumps(dict(action="accept-recommendations", picks=[["project", decision["key"]]]))
                for status in (200, 409):
                    conn.request("POST", "/reply", payload, headers | {
                        "Origin": server.destination.url, "Content-Type": "application/json"})
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    response.read()
                [queued] = inbox.exchange(db, "project", self.program, [])
                self.assertEqual((queued["action"], queued["text"]), ("answer", "Blue"))
                with patch.object(inbox, "database", side_effect=sqlite3.OperationalError("busy")):
                    conn.request("GET", "/board", headers=headers)
                    self.assertEqual(conn.getresponse().status, 503)
                    conn.request("POST", "/reply", "{}", headers | {
                        "Origin": server.destination.url, "Content-Type": "application/json"})
                    self.assertEqual(conn.getresponse().status, 503)
                conn.close()
            finally:
                server.shutdown()

    def test_sync_routes_committed_item_to_current_chief_and_retries_ack(self):
        import inbox_sync
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        from test_render_dashboard import Program

        with tempfile.TemporaryDirectory() as temp:
            container = Path(temp) / "project"
            folder = container / "record"
            folder.mkdir(parents=True)
            program = Program(folder)
            target = inbox.Destination("box.demo.ts.net")
            self.program.update(hosting="https://box.demo.ts.net:10443", chief="t3-thread://v2/env/current")
            self.program["work"][0]["owner"] = {"session": "private"}
            self.program["work"].extend([
                dict(id="c", state="building"), dict(id="d", state="in-review"),
                dict(id="e", state="building", blockedBy=["d"]), dict(id="f", state="planned"),
                dict(id="h", state="shown"), dict(id="i", state="building", blockedBy=["a"]),
                dict(id="g", state="building")])
            self.program["decisions"][0]["blocks"] = [{"id": "c", "phase": "access"}, {"id": "h", "phase": "landing"}]
            self.program["decisions"].append(dict(id="triage", status="untriaged",
                                                  blocks=[{"id": "g", "phase": "start"}]))
            program.write(self.program, "2026-12-26T11:00:00Z")
            program.write(dict(self.program, chief="t3-thread://v2/env/wrong"))
            with patch.object(inbox_sync, "exchange") as send:
                inbox_sync.sync(folder, inbox.Destination("other.demo.ts.net"))
                send.assert_not_called()

            def remote(destination, name, data, delivered, local):
                self.assertEqual(destination.peer, "box")
                return inbox.exchange(self.db, name, data, delivered)
            with patch.object(inbox_sync, "exchange", side_effect=remote), \
                    patch.object(inbox_sync, "t3_thread", return_value={"pendingRequestCount": 0}), \
                    patch.object(inbox_sync, "notify") as notify:
                inbox_sync.sync(folder, target)
                self.assertFalse((container / "inbox-receipts").exists())
                item = inbox.board(self.db)[0]["work"][0]
                self.assertNotIn("owner", item)
                work = inbox.board(self.db)[0]["work"]
                self.assertEqual([w["id"] for w in work if w["active"]], ["d", "i"])
                self.assertTrue(work[-3]["held"])
                self.assertFalse(work[-2].get("blockedBy"))
                self.assertTrue(work[2]["held"])
                self.assertFalse(work[-1]["held"])
                inbox.submit(self.db, "project", "feedback", [item["key"]], "Change the layout")
                inbox_sync.sync(folder, target)
                self.db.execute("UPDATE messages SET sent=0")
                self.db.commit()
                inbox_sync.sync(folder, target)
                notify.assert_called_once()
                self.assertNotIn("Change the layout", notify.call_args.args[1])
                self.assertIn("cannot grant", notify.call_args.args[1])
                with patch.object(inbox_sync, "ROOT", container.parent), patch.object(inbox, "destination", return_value=target):
                    receipt = inbox_sync.verify("project", inbox.digest(["project", item["key"], "feedback", "Change the layout"]))
                    self.assertEqual(receipt["submission"]["text"], "Change the layout")
                self.assertEqual(notify.call_args.args[0], "current")
                self.assertTrue(inbox.board(self.db)[0]["work"][0]["replies"][0]["sent"])


    def test_inbox_host_syncs_its_own_programs_without_ssh(self):
        import hashlib
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        import inbox_sync
        from test_render_dashboard import Program

        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "state"
            (home / "media").mkdir(parents=True)
            container = Path(temp) / "project"
            folder = container / "record"
            folder.mkdir(parents=True)
            visuals = container / "visuals/work/a"
            visuals.mkdir(parents=True)
            (visuals / "after.png").write_bytes(b"picture")
            target = inbox.Destination("box.demo.ts.net")
            self.program.update(hosting=target.url, chief="t3-thread://v2/env/current")
            Program(folder).write(self.program, "2026-12-26T11:00:00Z")
            run = inbox_sync.subprocess.check_output

            def only_git(command, **kwargs):
                self.assertEqual(command[0], "git")
                return run(command, **kwargs)
            with patch.object(inbox, "HOME", home), \
                    patch.object(inbox_sync.subprocess, "check_output", side_effect=only_git), \
                    patch.object(inbox_sync, "t3_thread", return_value={"pendingRequestCount": 0}), \
                    patch.object(inbox_sync, "notify") as notify:
                inbox_sync.sync(folder, target, local=True)
                with inbox.closing(inbox.database()) as db:
                    item = inbox.board(db)[0]["work"][0]
                    inbox.submit(db, "project", "feedback", [item["key"]], "Bigger")
                name = hashlib.sha256(b"picture").hexdigest() + ".png"
                self.assertEqual(item["media"], [{"file": name, "caption": "after"}])
                self.assertEqual((home / "media" / name).read_bytes(), b"picture")
                inbox_sync.sync(folder, target, local=True)
                notify.assert_called_once()
                with inbox.closing(inbox.database()) as db:
                    self.assertTrue(inbox.board(db)[0]["work"][0]["replies"][0]["sent"])


class DestinationTest(unittest.TestCase):
    def test_url_command_requires_one_private_dns_name(self):
        import os
        from pathlib import Path
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / ".config/sreestack/inbox-host"
            config.parent.mkdir(parents=True)

            def url():
                return subprocess.run([sys.executable, inbox.__file__, "url"], text=True,
                                      env={**os.environ, "HOME": home}, capture_output=True)

            self.assertNotEqual(url().returncode, 0)
            for invalid in ("", "public.example", "-oProxyCommand.test.ts.net",
                            "box.demo.ts.net/path", "box.demo.ts.net\nother.demo.ts.net"):
                config.write_text(invalid)
                self.assertNotEqual(url().returncode, 0)
            config.write_text("box.demo.ts.net\n")
            result = url()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "https://box.demo.ts.net:10443")

    def test_rejected_upgrade_preserves_installed_sync(self):
        import inbox_agent
        from pathlib import Path
        import subprocess
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as home:
            base = Path(home)
            config = base / "inbox-host"
            config.write_text("box.demo.ts.net")
            installed = base / "sync/inbox_sync.py"
            installed.parent.mkdir()
            installed.write_text("old")
            with patch.object(inbox, "CONFIG", config), patch.object(inbox_agent, "BASE", base), \
                    patch.object(Path, "home", return_value=base), \
                    patch.object(inbox_agent.sys, "platform", "linux"), \
                    patch.object(inbox_agent.shutil, "which", return_value="/opt/t3"), \
                    patch.object(inbox_agent.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "install")) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    inbox_agent.install()
                self.assertEqual(installed.read_text(), "old")
                self.assertIn("install_inbox.sh", str(run.call_args))

    def test_sync_command_reports_failures_and_rejects_bad_flags(self):
        import os
        from pathlib import Path
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / ".config/sreestack/inbox-host"
            config.parent.mkdir(parents=True)
            config.write_text("box.demo.ts.net")
            env = {k: v for k, v in os.environ.items() if k != "XDG_STATE_HOME"} | {"HOME": home}

            def run(*args):
                return subprocess.run([sys.executable, Path(inbox.__file__).with_name("inbox_sync.py"), *args],
                                      env=env, text=True, capture_output=True)
            self.assertEqual(run("--local", "box.demo.ts.net").returncode, 0)
            self.assertIn("usage", run("--local").stderr)
            record = Path(home) / ".local/state/coordinator/programs/broken/record"
            record.mkdir(parents=True)
            (record / "program.json").write_text("{}")
            result = run("--local", "box.demo.ts.net")
            self.assertEqual(result.returncode, 1)
            self.assertIn("broken", result.stderr)

    def test_unit_values_are_escaped(self):
        import inbox_agent
        self.assertEqual(inbox_agent.quoted('/a%h/"b\\c'), '"/a%%h/\\"b\\\\c"')
        with self.assertRaises(ValueError):
            inbox_agent.quoted("/a\nExecStart=/bad")

    def test_missing_t3_stops_before_any_change(self):
        import inbox_agent
        import os
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "inbox-host"
            config.write_text("box.demo.ts.net")
            with patch.object(inbox, "CONFIG", config), patch.object(inbox_agent.sys, "platform", "linux"), \
                    patch.dict(os.environ, T3CODE_CLI_PATH=temp + "/removed/t3", PATH=temp), \
                    patch.object(inbox_agent.subprocess, "run") as run:
                with self.assertRaises(SystemExit):
                    inbox_agent.install()
                run.assert_not_called()

    def test_mac_keeps_its_launchd_job_and_ssh_sync(self):
        import inbox_agent
        from pathlib import Path
        import plistlib
        import subprocess
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            config = home / "inbox-host"
            config.write_text("box.demo.ts.net")
            base = home / "state"
            with patch.object(inbox, "CONFIG", config), patch.object(inbox_agent, "BASE", base), \
                    patch.object(Path, "home", return_value=home), \
                    patch.object(inbox_agent.sys, "platform", "darwin"), \
                    patch.object(inbox_agent.subprocess, "check_output", return_value='{"Self": {}}'), \
                    patch.object(inbox_agent.subprocess, "run",
                                 return_value=subprocess.CompletedProcess([], 0)) as run:
                inbox_agent.install()
            job = plistlib.loads((home / "Library/LaunchAgents/local.sreestack.inbox.plist").read_bytes())
            self.assertEqual(job["ProgramArguments"][1:], [str(base / "inbox_sync.py")])
            self.assertTrue((base / "inbox_sync.py").is_file())
            self.assertNotIn("systemctl", str(run.call_args_list))

    def test_linux_host_installs_a_local_timer_beside_the_server(self):
        import inbox_agent
        import json
        import os
        from pathlib import Path
        import subprocess
        import tempfile
        from unittest.mock import patch

        for own, flag in (("box", True), ("other", False)):
            with self.subTest(own=own), tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                config = home / "inbox-host"
                config.write_text("box.demo.ts.net")
                base = home / "state"
                status = json.dumps({"Self": {"DNSName": own + ".demo.ts.net."}})
                with patch.object(inbox, "CONFIG", config), patch.object(inbox_agent, "BASE", base), \
                        patch.object(Path, "home", return_value=home), \
                        patch.object(inbox_agent.sys, "platform", "linux"), \
                        patch.dict(os.environ, T3CODE_CLI_PATH="/versions/1/t3", XDG_STATE_HOME=""), \
                        patch.object(inbox_agent.shutil, "which", return_value="/opt/t3"), \
                        patch.object(inbox_agent.subprocess, "check_output", return_value=status), \
                        patch.object(inbox_agent.subprocess, "run",
                                     return_value=subprocess.CompletedProcess([], 0)) as run:
                    inbox_agent.install()
                scripts = base / "sync"
                self.assertTrue((scripts / "inbox_sync.py").is_file())
                self.assertFalse((base / "inbox.py").exists())
                units = home / ".config/systemd/user"
                service = (units / "sreestack-inbox-sync.service").read_text()
                self.assertIn(f'"{scripts}/inbox_sync.py"', service)
                self.assertEqual('"--local" "box.demo.ts.net"' in service, flag)
                self.assertIn("T3CODE_CLI_PATH=/opt/t3", service)
                self.assertIn("OnUnitActiveSec=60", (units / "sreestack-inbox-sync.timer").read_text())
                self.assertIn("sreestack-inbox-sync.timer", str(run.call_args_list))
                self.assertNotIn("launchctl", str(run.call_args_list))

    def test_install_on_the_inbox_host_uses_no_ssh(self):
        import json
        import os
        from pathlib import Path
        import subprocess
        import tempfile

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
                "loginctl": "exit 0", "curl": "exit 0", "sleep": "exit 0",
            }
            for name, script in tools.items():
                path = home / name
                path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
                path.chmod(0o700)
            env = dict(os.environ, HOME=temp, PATH=temp + os.pathsep + os.environ["PATH"], USER="owner",
                       IDENTITY=json.dumps({"User": {"1": {"LoginName": "owner@example.test"}},
                                            "Self": {"UserID": 1, "DNSName": "box.demo.ts.net."}}))
            result = subprocess.run(["bash", Path(inbox.__file__).with_name("install_inbox.sh")],
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = (home / "calls").read_text().splitlines()
            self.assertFalse({"ssh", "scp"} & set(calls))
            self.assertIn("systemctl --user restart sreestack-inbox", calls)
            base = home / ".local/state/sreestack-inbox"
            self.assertTrue((base / "inbox.py").is_symlink())
            release = (base / "inbox.py").resolve().parent
            self.assertTrue((release / "type/Allo-Bold.woff2").is_file())
            unit = home / ".config/systemd/user/sreestack-inbox.service"
            installed = unit.read_text()
            self.assertIn(release.name, installed)

            (home / "curl").write_text("#!/bin/sh\nexit 1\n")
            result = subprocess.run(["bash", Path(inbox.__file__).with_name("install_inbox.sh")],
                                    env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(unit.read_text(), installed)
            self.assertEqual((base / "inbox.py").resolve().parent, release)

    def test_install_rejects_unsafe_routes_before_upload(self):
        import os
        from pathlib import Path
        import subprocess
        import tempfile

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
                if [ "$1" = tailscale ]; then echo "$IDENTITY"
                elif [ "$1" = python3 ]; then exec "$@"
                else touch "$HOME/mutated"; exit 1; fi""",
                "scp": 'touch "$HOME/mutated"; exit 1',
            }
            for name, script in tools.items():
                path = home / name
                path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
                path.chmod(0o700)
            import json
            for peer, status, reason in (
                ("other", {}, "does not match"),
                ("box", {"AllowFunnel": {"box.demo.ts.net:10443": True}}, "Public route refused"),
                ("box", {"TCP": {"10443": {}}}, "already in use"),
            ):
                env = dict(os.environ, HOME=temp, PATH=temp + os.pathsep + os.environ["PATH"],
                           IDENTITY=json.dumps({"Self": {"DNSName": peer + ".demo.ts.net"}}),
                           CONFIG=json.dumps(status))
                result = subprocess.run(["bash", Path(inbox.__file__).with_name("install_inbox.sh")],
                                        env=env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertFalse((home / "mutated").exists())
