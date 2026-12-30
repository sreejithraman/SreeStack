"""Independent fixture builders for the native Coordinator CLI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

SKILL = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("COORDINATOR_BIN", SKILL / "bin/coordinator")).resolve()
GIT_ENV = {**{k: v for k, v in os.environ.items() if k != "T3CODE_THREAD_ID" and not k.startswith("GIT_")},
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Test",
           "GIT_AUTHOR_EMAIL": "test@example.com", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}


def example():
    return json.loads((SKILL / "assets/example-state.json").read_text())


def work(state, identity):
    return next(row for row in state["work"] if row["id"] == identity)


def decision(state, identity):
    return next(row for row in state["decisions"] if row["id"] == identity)


def content_name(content, suffix):
    return f"files/{hashlib.sha256(content).hexdigest()[:16]}{suffix.lower()}"


def quoted(value):
    return json.dumps(" ".join(value.split()), ensure_ascii=False)


def revision(row):
    history = {"date", "source", "answerSource", "rationale", "applied", "escalation", "supersedes", "batchable"}
    encoded = json.dumps({k: v for k, v in row.items() if k not in history}, sort_keys=True)
    return hashlib.sha256(encoded.encode()).hexdigest()[:10]


def decision_prompt(row, state, action):
    return (f'Decision {quoted(row["id"])} (revision {revision(row)}) in {quoted(state["title"])}\n'
            f'Question: {quoted(row["question"])}\n{action}')


def assess(state):
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "program.json"
        source.write_text(json.dumps(state))
        result = subprocess.run([BINARY, "assess", source], env=GIT_ENV, capture_output=True, text=True, check=True)
        return json.loads(result.stdout)


class Program:
    def __init__(self, directory, *, init=True):
        self.folder = Path(directory)
        self.source = self.folder / "program.json"
        if init:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.git("init", "-q")

    def git(self, *args, env=GIT_ENV):
        subprocess.run(["git", "-C", str(self.folder), *args], check=True, capture_output=True, env=env)

    def write(self, state, committed_at=None, git_config=()):
        self.source.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n")
        if committed_at:
            self.git("add", "program.json")
            config_args = [arg for item in git_config for arg in ("-c", item)]
            self.git(*config_args, "commit", "-q", "-m", "write", "program.json",
                     env={**GIT_ENV, "GIT_COMMITTER_DATE": committed_at})
