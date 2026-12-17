import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).parent
GUARD = SCRIPTS / "op-guard"
TOKEN = "tok-good"
REF = "op://vault/item/field"
VALUE = f"secret:{REF}"

# Stands in for the real 1Password CLI. Values are "secret:<ref>" (FAKE_VALUE overrides),
# whoami needs the good token, and `run` notes whether masking was turned off.
FAKE_OP = r"""#!/bin/sh
case $1 in
  whoami) [ "${OP_SERVICE_ACCOUNT_TOKEN:-}" = tok-good ] ;;
  read)
    out= ref=
    while [ $# -gt 0 ]; do
      case $1 in
        --out-file|-o) out=$2; shift ;; --out-file=*) out=${1#*=} ;; -o?*) out=${1#-o} ;; op://*) ref=$1 ;;
      esac; shift
    done
    if [ -n "${FAKE_VALUE:-}" ]; then v=$FAKE_VALUE; else v="secret:$ref"; fi
    if [ -n "$out" ]; then printf %b "$v" > "$out"; else printf %b "$v"; fi ;;
  run)
    [ -z "${OP_RUN_NO_MASKING:-}" ] || echo nomask > "$HOME/run-nomask"
    while [ $# -gt 0 ] && [ "$1" != -- ]; do shift; done
    [ $# -gt 0 ] || exit 0  # no command, as with --help
    shift
    for v in $(env | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=op:\/\/.*/\1/p'); do
      eval "r=\$$v"; export "$v=secret:$r"
    done
    exec "$@" ;;
  *) echo "ran: $*" ;;
esac
"""


class OpGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        self.guard_bin = root / "guard-bin"
        real_bin = root / "real-bin"
        self.guard_bin.mkdir()
        real_bin.mkdir()
        (real_bin / "op").write_text(FAKE_OP)
        (real_bin / "op").chmod(0o755)
        self.base_env = {
            "PATH": f"{self.guard_bin}:{real_bin}:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(root),
            "LANG": "C",
        }
        out = subprocess.run([str(GUARD), "install", str(self.guard_bin)], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def env(self, token=True, extra=None):
        env = dict(self.base_env)
        if token:
            env["OP_SERVICE_ACCOUNT_TOKEN"] = TOKEN
        env.update(extra or {})
        return env

    def sh(self, script, token=True, extra=None):
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True,
                              env=self.env(token, extra), cwd=self.root)

    def assert_refused(self, script, **kw):
        out = self.sh(script, **kw)
        if "|" not in script and "$(" not in script:  # these exit with another command's status
            self.assertEqual(out.returncode, 2, (script, out))
        self.assertNotIn("secret:", out.stdout + out.stderr.replace(REF, ""))
        self.assertIn("refused", out.stderr)
        self.assertIn("with-secret", out.stderr)

    def test_personal_use_passes_through(self):
        out = self.sh(f"op read {REF}", token=False)
        self.assertEqual((out.returncode, out.stdout), (0, VALUE))

    def test_printing_a_value_is_refused_wherever_it_goes(self):
        for script in (f"op read {REF}", f"op read {REF} > /dev/stdout", f"op read {REF} >&2",
                       f"op --account x read {REF}", "op inject -i template", f"sh -c 'op read {REF}'",
                       f"( op read {REF} )", f"bash -c 'true; op read {REF}'",
                       # Pipes and $() too: a filter like tr or head would print the value.
                       f"op read {REF} | tr -d x", f"echo \"$(op read {REF})\"", f"op read {REF} > /dev/null",
                       # --cache takes no value, and an out-file can be a device rather than a file.
                       f"op --cache read {REF}", f"op read -o /dev/stdout {REF}",
                       f"op read --out-file=/dev/stderr {REF}", f"op read -o/dev/fd/1 {REF}",
                       f"op read -o=/dev/stdout {REF}",
                       # Every destination counts, not just the first file named.
                       f"op read -o good --out-file= {REF}", f"op read -o good -o /dev/stderr {REF}"):
            self.assert_refused(script)

    def test_harness_captures_are_refused(self):
        guard = str(self.guard_bin / "op")
        # Run straight from the "harness", with no shell between: a pipe, a file it holds, a socket.
        out = subprocess.run([guard, "read", REF], capture_output=True, text=True, env=self.env())
        self.assertEqual(out.returncode, 2, out)
        self.assertNotIn("secret:", out.stdout)
        with open(self.root / "capture", "w+") as capture:
            code = subprocess.run([guard, "read", REF], stdout=capture, stderr=subprocess.DEVNULL, env=self.env()).returncode
            self.assertEqual(code, 2)
        self.assertNotIn("secret:", (self.root / "capture").read_text())
        mine, theirs = socket.socketpair()
        with mine, theirs:
            code = subprocess.run([guard, "read", REF], stdout=theirs, stderr=subprocess.DEVNULL, env=self.env()).returncode
            self.assertEqual(code, 2)
            mine.setblocking(False)
            try:
                got = mine.recv(100)
            except BlockingIOError:
                got = b""
            self.assertNotIn(b"secret:", got)

    def test_help_passes_through(self):
        for script in ("op read --help", "op item get -h", "op run --help"):
            self.assertEqual(self.sh(script).returncode, 0, script)
        self.assert_refused(f"op read --help=false {REF}")
        self.assert_refused("op run --no-masking --help=false -- true")

    def test_an_out_file_is_allowed(self):
        out = self.sh(f"op read --out-file a {REF} && op read -o b {REF} && op read --out-file=c {REF} && op read -od {REF}")
        self.assertEqual((out.returncode, out.stdout), (0, ""), out.stderr)
        for name in "abcd":
            self.assertEqual((self.root / name).read_text(), VALUE)

    def test_item_get_never_prints_values(self):
        for script in ("op item get x --reveal", "op item get x --reveal=true", "op item get x --otp",
                       "op item get x --format json", "op item get x --format=json", "op document get x",
                       "op item get x --reveal | cat >/dev/null"):
            self.assert_refused(script)
        self.assert_refused("op item get x --vault v", extra={"OP_FORMAT": "json"})
        for ok in ("op item get x", "op document get x --out-file d",
                   "op item list --format json"):
            self.assertEqual(self.sh(ok).returncode, 0, ok)

    def test_run_without_masking_is_refused(self):
        self.assert_refused("op run --no-masking -- true")
        self.assert_refused("op run --no-masking=true -- true")
        self.assert_refused("op run -- true", extra={"OP_RUN_NO_MASKING": "true"})
        self.assertEqual(self.sh("op run -- true").returncode, 0)
        self.assertEqual(self.sh("op run -- true", extra={"OP_RUN_NO_MASKING": "false"}).returncode, 0)
        self.assertEqual(self.sh("op run --no-masking=false -- true").returncode, 0)

    def token_file(self, content=TOKEN + "\n", mode=0o600):
        path = self.root / "op-token"
        path.write_text(content)
        path.chmod(mode)
        return {"OP_AGENT_TOKEN_FILE": str(path)}

    def test_token_file_keeps_token_out_of_the_environment(self):
        extra = self.token_file()
        out = self.sh(f"op whoami && op read -o v {REF}", token=False, extra=extra)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual((self.root / "v").read_text(), VALUE)
        self.assert_refused(f"op read {REF}", token=False, extra=extra)
        # `op run` keeps the token from its command, but leaves the file so `op` inside still works.
        out = self.sh("op run -- sh -c 'env > seen; op whoami'", token=False, extra=extra)
        self.assertEqual(out.returncode, 0, out.stderr)
        seen = (self.root / "seen").read_text()
        self.assertNotIn("OP_SERVICE_ACCOUNT_TOKEN", seen)
        self.assertIn("OP_AGENT_TOKEN_FILE", seen)

    def test_a_bad_token_file_stops_instead_of_falling_back(self):
        cases = {"missing": lambda: {"OP_AGENT_TOKEN_FILE": str(self.root / "missing")},
                 "set but empty": lambda: {"OP_AGENT_TOKEN_FILE": ""},
                 "empty": lambda: self.token_file(""),
                 "group-readable": lambda: self.token_file(mode=0o640)}
        for label, make in cases.items():
            out = self.sh("op whoami && op item list", token=False, extra=make())
            self.assertEqual(out.returncode, 2, label)
            self.assertIn("token file", out.stderr, label)
            self.assertNotIn("ran:", out.stdout, label)
        self.assertEqual(self.sh("op whoami", token=False, extra=self.token_file(mode=0o400)).returncode, 0)

    def test_check_and_install(self):
        out = self.sh("op-guard check")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("op: guarded", out.stdout)
        self.assertIn(str(self.root / "real-bin/op"), out.stdout)
        out = self.sh("op-guard check", token=False, extra=self.token_file())
        self.assertIn("token: file", out.stdout)
        self.assertNotIn(TOKEN, out.stdout)
        out = self.sh("op-guard check", token=False, extra={"OP_AGENT_TOKEN_FILE": ""})
        self.assertIn("token: OP_AGENT_TOKEN_FILE set but empty", out.stdout)
        again = subprocess.run([str(GUARD), "install", str(self.guard_bin)], capture_output=True, text=True)
        self.assertEqual(again.returncode, 0, again.stderr)
        other = self.root / "other"
        other.mkdir()
        (other / "op").write_text("#!/bin/sh\n")
        refused = subprocess.run([str(GUARD), "install", str(other)], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 2)

    def test_a_second_guard_copy_is_skipped(self):
        # A copied install earlier on PATH must find the real op, not bounce between guards.
        copy = self.root / "copy-bin"
        copy.mkdir()
        (copy / "op").write_text(GUARD.read_text())
        (copy / "op").chmod(0o755)
        path = f"{copy}:{self.base_env['PATH']}"
        out = subprocess.run(["sh", "-c", "op whoami && op-guard check"], capture_output=True, timeout=10,
                             text=True, env={**self.env(), "PATH": path}, cwd=self.root)
        self.assertEqual(out.returncode, 0, out)
        self.assertIn(str(self.root / "real-bin/op"), out.stdout)

    def test_with_secret_env(self):
        out = self.sh(
            f"with-secret --env KEY={REF} -- sh -c 'printf %s \"$KEY\" > value; env > seen; echo \"len ${{#KEY}}\"'",
            extra={"UNRELATED": "op://other/item/field", "OP_RUN_NO_MASKING": "true"},
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual((self.root / "value").read_text(), VALUE)
        seen = (self.root / "seen").read_text()
        for name in ("OP_SERVICE_ACCOUNT_TOKEN", "OP_AGENT_TOKEN_FILE", "UNRELATED", "OP_RUN_NO_MASKING"):
            self.assertNotIn(name, seen)
        self.assertFalse((self.root / "run-nomask").exists())
        self.assertIn("len", out.stdout)

    def test_with_secret_stdin(self):
        # Every byte arrives, and an exported variable of the helper's doesn't leak the value.
        out = self.sh(f"with-secret --stdin {REF} -- sh -c 'cat > value; printenv value _ws_value || true'",
                      extra={"FAKE_VALUE": "ab\\n\\n", "value": "old"})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual((self.root / "value").read_bytes(), b"ab\n\n")
        self.assertNotIn("ab", out.stdout)
        out = self.sh(f"with-secret --stdin {REF} -- sh -c 'exit 3'")
        self.assertEqual(out.returncode, 3)

    def test_with_secret_rejects_bad_input(self):
        for bad in ("with-secret -- true", f"with-secret --env 1X={REF} -- true", "with-secret --env K=plain -- true",
                    f"with-secret --env K={REF}", "with-secret --stdin plain -- true", f"with-secret {REF} -- true"):
            self.assertEqual(self.sh(bad).returncode, 2, bad)

    def write_env(self, text, mode=0o600):
        agents = self.root / "agents"
        agents.mkdir(mode=0o700, exist_ok=True)
        env_file = agents / "shared.env"
        env_file.write_text(text)
        env_file.chmod(mode)
        return agents, env_file

    def test_move_token(self):
        agents, env_file = self.write_env(
            f"# Shared\nOTHER=1\nexport OP_SERVICE_ACCOUNT_TOKEN=\"{TOKEN}\"\n"
            f"  export   OP_SERVICE_ACCOUNT_TOKEN = '{TOKEN}'\nOP_BIOMETRIC_UNLOCK_ENABLED=false\n")
        out = self.sh(f"op-guard move-token {env_file}", token=False)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn(TOKEN, out.stdout + out.stderr)
        token_file = agents.resolve() / "op-token"  # macOS temp folders sit behind a link
        self.assertEqual(token_file.read_text(), TOKEN + "\n")
        self.assertEqual(stat.S_IMODE(token_file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
        self.assertEqual(env_file.read_text(),
                         f"# Shared\nOTHER=1\nOP_BIOMETRIC_UNLOCK_ENABLED=false\nOP_AGENT_TOKEN_FILE={token_file}\n")
        self.assertEqual(sorted(p.name for p in agents.iterdir()), ["op-token", "shared.env"])
        loaded = subprocess.run(["sh", str(SCRIPTS / "load-env.sh")], capture_output=True, text=True,
                                env=self.env(False, {"AGENTS_SHARED_ENV": str(env_file)})).stdout
        self.assertNotIn(TOKEN, loaded)
        self.assertIn("OP_AGENT_TOKEN_FILE", loaded)
        again = self.sh(f"op-guard move-token {env_file}", token=False)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("already", again.stdout)

    def test_move_token_refuses_without_changing_anything(self):
        original = f"OP_SERVICE_ACCOUNT_TOKEN={TOKEN}\nOTHER=1\n"
        agents, env_file = self.write_env(original)
        taken = agents / "taken"
        taken.write_text("keep")
        (agents / "a-dir").mkdir()
        link = agents / "link.env"
        link.symlink_to(env_file)
        cases = [
            f"op-guard move-token {env_file} {env_file}",
            f"op-guard move-token {env_file} {taken}",
            f"op-guard move-token {env_file} {agents / 'a-dir'}",
            f"op-guard move-token {env_file} relative-token",
            f"op-guard move-token {link}",
        ]
        for script in cases:
            out = self.sh(script, token=False)
            self.assertEqual(out.returncode, 2, script)
            self.assertNotIn(TOKEN, out.stdout + out.stderr, script)
            self.assertEqual(env_file.read_text(), original, script)
            self.assertEqual(taken.read_text(), "keep", script)
        self.assertEqual(sorted(p.name for p in agents.iterdir()), ["a-dir", "link.env", "shared.env", "taken"])
        bad = self.write_env("OP_SERVICE_ACCOUNT_TOKEN=tok-bad\nOTHER=1\n")[1]
        out = self.sh(f"op-guard move-token {bad}", token=False)
        self.assertEqual(out.returncode, 2)
        self.assertNotIn("tok-bad", out.stdout + out.stderr)
        self.assertEqual(bad.read_text(), "OP_SERVICE_ACCOUNT_TOKEN=tok-bad\nOTHER=1\n")


if __name__ == "__main__":
    unittest.main()
