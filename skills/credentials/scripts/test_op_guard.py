import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).parent
GUARD = SCRIPTS / "op-guard"
TOKEN = "tok-good"
REF = "op://vault/item/field"

# Stands in for the real 1Password CLI: values are "secret:<ref>", whoami needs the good token.
FAKE_OP = r"""#!/bin/sh
case $1 in
  whoami) [ "${OP_SERVICE_ACCOUNT_TOKEN:-}" = tok-good ] ;;
  read) for a; do case $a in op://*) printf 'secret:%s' "$a" ;; esac; done ;;
  run)
    while [ $# -gt 0 ] && [ "$1" != -- ]; do shift; done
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

    def sh(self, script, token=True, extra=None):
        env = dict(self.base_env)
        if token:
            env["OP_SERVICE_ACCOUNT_TOKEN"] = TOKEN
        env.update(extra or {})
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, env=env, cwd=self.root)

    def assert_refused(self, script, **kw):
        out = self.sh(script, **kw)
        self.assertEqual(out.returncode, 2, out)
        self.assertNotIn("secret:", out.stdout)
        self.assertIn("refused", out.stderr)
        self.assertIn("with-secret", out.stderr)

    def test_personal_use_passes_through(self):
        out = self.sh(f"op read {REF}", token=False)
        self.assertEqual((out.returncode, out.stdout), (0, f"secret:{REF}"))

    def test_read_into_own_output_is_refused(self):
        self.assert_refused(f"op read {REF}")
        self.assert_refused(f"op read {REF} > /dev/stdout")
        self.assert_refused(f"op --account x read {REF}")
        self.assert_refused(f"op inject -i template")
        self.assert_refused(f"sh -c 'op read {REF}'")
        self.assert_refused(f"( op read {REF} )")
        self.assert_refused(f"bash -c 'true; op read {REF}'")

    def test_read_into_a_consumer_is_allowed(self):
        out = self.sh(f"op read {REF} | cat > piped; x=$(op read {REF}); [ \"$x\" = secret:{REF} ] && op read {REF} > file && cat piped")
        self.assertEqual((out.returncode, out.stdout), (0, f"secret:{REF}"), out.stderr)
        self.assertEqual((self.root / "file").read_text(), f"secret:{REF}")
        out = self.sh(f"op read --out-file f {REF}; op read -o f {REF}")
        self.assertEqual(out.returncode, 0, out.stderr)
        # A subshell inside $() (as bash 3.2 forks) and a redirect to /dev/null are consumers too.
        out = self.sh(f"x=$( (op read {REF}) ); [ \"$x\" = secret:{REF} ] && op read {REF} >/dev/null && bash -c 'y=$(op read {REF}); echo ${{#y}}'")
        self.assertEqual((out.returncode, out.stdout.strip()), (0, str(len(f"secret:{REF}"))), out.stderr)

    def test_item_get_values_only_into_a_consumer(self):
        self.assert_refused("op item get x --reveal")
        self.assert_refused("op item get x --format json")
        self.assert_refused("op item get x --format=json")
        self.assert_refused("op document get x")
        for ok in ("op item get x", "op item get x --reveal | cat >/dev/null", "op document get x --out-file d", "op item list --format json"):
            self.assertEqual(self.sh(ok).returncode, 0, ok)

    def test_run_without_masking_is_refused(self):
        self.assert_refused("op run --no-masking -- true")
        self.assertEqual(self.sh("op run -- true").returncode, 0)

    def test_token_file_keeps_token_out_of_the_environment(self):
        token_file = self.root / "op-token"
        token_file.write_text(TOKEN + "\n")
        out = self.sh("op whoami && op read " + REF + " | wc -c", token=False, extra={"OP_AGENT_TOKEN_FILE": str(token_file)})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assert_refused(f"op read {REF}", token=False, extra={"OP_AGENT_TOKEN_FILE": str(token_file)})
        out = self.sh("op whoami", token=False, extra={"OP_AGENT_TOKEN_FILE": str(self.root / "missing")})
        self.assertEqual(out.returncode, 2)
        self.assertIn("can't read the token file", out.stderr)

    def test_check_and_install(self):
        out = self.sh("op-guard check" if False else f"{GUARD} check")
        self.assertIn("op: guarded", out.stdout)
        self.assertIn(str(self.root / "real-bin/op"), out.stdout)
        self.assertNotIn(TOKEN, out.stdout)
        again = subprocess.run([str(GUARD), "install", str(self.guard_bin)], capture_output=True, text=True)
        self.assertEqual(again.returncode, 0, again.stderr)
        other = self.root / "other"
        other.mkdir()
        (other / "op").write_text("#!/bin/sh\n")
        refused = subprocess.run([str(GUARD), "install", str(other)], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 2)

    def test_with_secret_env(self):
        out = self.sh(
            f"with-secret --env KEY={REF} -- sh -c 'printf %s \"$KEY\" > value; env > seen; echo \"len ${{#KEY}}\"'",
            extra={"UNRELATED": "op://other/item/field"},
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual((self.root / "value").read_text(), f"secret:{REF}")
        seen = (self.root / "seen").read_text()
        self.assertNotIn("OP_SERVICE_ACCOUNT_TOKEN", seen)
        self.assertNotIn("OP_AGENT_TOKEN_FILE", seen)
        self.assertNotIn("UNRELATED", seen)
        self.assertIn("len", out.stdout)

    def test_with_secret_stdin(self):
        out = self.sh(f"with-secret --stdin {REF} -- sh -c 'cat > value'")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual((self.root / "value").read_text(), f"secret:{REF}")
        self.assertNotIn("secret:", out.stdout + out.stderr)

    def test_with_secret_rejects_bad_input(self):
        for bad in ("with-secret -- true", f"with-secret --env 1X={REF} -- true", "with-secret --env K=plain -- true",
                    f"with-secret --env K={REF}", "with-secret --stdin plain -- true"):
            self.assertEqual(self.sh(bad).returncode, 2, bad)

    def test_move_token(self):
        agents = self.root / "agents"
        agents.mkdir(mode=0o700)
        env_file = agents / "shared.env"
        env_file.write_text(f"# Shared\nOTHER=1\nexport OP_SERVICE_ACCOUNT_TOKEN=\"{TOKEN}\"\nOP_BIOMETRIC_UNLOCK_ENABLED=false\n")
        env_file.chmod(0o600)
        out = self.sh(f"{GUARD} move-token {env_file}", token=False)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn(TOKEN, out.stdout + out.stderr)
        token_file = agents / "op-token"
        self.assertEqual(token_file.read_text(), TOKEN + "\n")
        self.assertEqual(stat.S_IMODE(token_file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
        self.assertEqual(env_file.read_text(),
                         f"# Shared\nOTHER=1\nOP_BIOMETRIC_UNLOCK_ENABLED=false\nOP_AGENT_TOKEN_FILE={token_file}\n")
        again = self.sh(f"{GUARD} move-token {env_file}", token=False)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("already", again.stdout)

    def test_move_token_keeps_everything_when_the_token_fails(self):
        env_file = self.root / "shared.env"
        original = "OP_SERVICE_ACCOUNT_TOKEN=tok-bad\nOTHER=1\n"
        env_file.write_text(original)
        out = self.sh(f"{GUARD} move-token {env_file}", token=False)
        self.assertEqual(out.returncode, 2)
        self.assertNotIn("tok-bad", out.stdout + out.stderr)
        self.assertEqual(env_file.read_text(), original)
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.startswith(("op-token", "shared.env."))), [])


if __name__ == "__main__":
    unittest.main()
