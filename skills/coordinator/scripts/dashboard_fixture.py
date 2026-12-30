"""Test data and independent expectations for the native Coordinator CLI."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from record_fixture import BINARY, GIT_ENV, SKILL, Program, content_name, decision, example, revision, work


EXAMPLE = SKILL / "assets" / "example-state.json"
ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")


def require_binary():
    if not BINARY.is_file() or not os.access(BINARY, os.X_OK):
        raise unittest.SkipTest("Build Coordinator or set COORDINATOR_BIN to run native tests")
    return BINARY


def render(state, stamp=None):
    binary = require_binary()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "program.json"
        path.write_text(json.dumps(state, ensure_ascii=False))
        args = [binary, "render", "--state", path, "--html"]
        if stamp:
            args.extend(["--head", stamp[0], "--at", stamp[1]])
        result = subprocess.run(args, capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError(result.stderr.strip())
        return result.stdout


def owner(name):
    return {"name": name, "start": "top-level", "route": "`t3_thread_send` to the coordinator"}
