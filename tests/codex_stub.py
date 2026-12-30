"""A stand-in `codex` executable that records each call and prints a scripted reply."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT = """#!{python} -I
import json, os, subprocess, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
args = sys.argv[1:]
key = "help" if "--help" in args else args[0]
reply = json.loads((here / "scenario.json").read_text())[key]


def file_arg(flag, prefix=""):
    for flag_name, value in zip(args, args[1:]):
        if flag_name == flag and value.startswith(prefix):
            value = value[len(prefix):]
            return Path(json.loads(value) if prefix else value).read_text()
    return None


record = {{
    "argv": args,
    "cwd": os.getcwd(),
    "env": dict(os.environ),
    "stdin": sys.stdin.read(),
    "instructions": file_arg("-c", "model_instructions_file="),
    "schema": file_arg("--output-schema"),
}}
with (here / "calls.jsonl").open("a") as handle:
    handle.write(json.dumps(record) + "\\n")
if reply.get("in_child"):
    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    (here / "worker.pid").write_text(str(worker.pid))
time.sleep(reply.get("sleep", 0))
sys.stdout.write(reply.get("stdout", ""))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(reply.get("code", 0))
"""

_FLAGS = [
    "--json",
    "--ephemeral",
    "--ignore-user-config",
    "--ignore-rules",
    "--skip-git-repo-check",
    "--sandbox",
    "--web-search",
    "--no-subagents",
    "--color",
    "--output-schema",
    "--disable",
]
MODELS = {"stdout": json.dumps({"models": [{"slug": "gpt-test"}, {"slug": "gpt-6.1-terra"}]})}
SIGNED_IN = {"stderr": "Logged in using ChatGPT\n"}
SIGNED_OUT = {"stderr": "Not logged in\n", "code": 1}


def help_without(*flags: str) -> dict[str, Any]:
    return {"stdout": "\n".join(flag for flag in _FLAGS if flag not in flags)}


def events(*items: dict[str, Any], code: int = 0) -> dict[str, Any]:
    return {"stdout": "".join(json.dumps(item) + "\n" for item in items), "code": code}


def answer(text: str) -> dict[str, Any]:
    return events(
        {"type": "thread.started", "thread_id": "t"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        {"type": "turn.completed", "usage": {"input_tokens": 900, "output_tokens": 80}},
    )


class CodexStub:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True)
        self.directory = directory
        self.path = directory / "codex"
        self.path.write_text(_SCRIPT.format(python=sys.executable))
        self.path.chmod(0o755)
        self.script(login=SIGNED_OUT)

    def script(self, **scenario: dict[str, Any]) -> None:
        (self.directory / "scenario.json").write_text(
            json.dumps({"help": help_without(), "login": SIGNED_IN, "debug": MODELS, **scenario})
        )

    def calls(self, command: str) -> list[dict[str, Any]]:
        log = self.directory / "calls.jsonl"
        if not log.exists():
            return []
        records = [json.loads(line) for line in log.read_text().splitlines()]
        return [
            record
            for record in records
            if record["argv"][0] == command and "--help" not in record["argv"]
        ]
