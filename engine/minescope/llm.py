"""Language model backends.

LlamaCppBackend runs llama.cpp's `llama-server` locally on the CI runner and talks to it over
localhost. No external inference API is used. MockBackend is a deterministic writer for tests and
for dry runs without a model; it only rearranges the fact sentences it is given.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests

log = logging.getLogger(__name__)


class LLMError(Exception):
    pass


@dataclass
class Completion:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    timings: dict = field(default_factory=dict)


THINK_RE = re.compile(r"<think>.*?</think>", re.S)


def strip_reasoning(text: str) -> str:
    text = THINK_RE.sub("", text)
    if "</think>" in text:          # model began without an opening tag
        text = text.split("</think>", 1)[1]
    return text.strip()


class Backend:
    name = "base"

    def chat(self, system: str, user: str, *, max_tokens: int = 1200, temperature: float = 0.4,
             json_mode: bool = False) -> Completion:
        raise NotImplementedError

    def close(self) -> None:
        pass


class LlamaCppBackend(Backend):
    name = "llama.cpp"

    def __init__(self, server_bin: str, model_path: Path, *, ctx: int = 8192, threads: int = 4,
                 port: int = 8089, timeout: float = 900, model_id: str = "local"):
        self.server_bin = server_bin
        self.model_path = Path(model_path)
        self.ctx = ctx
        self.threads = threads
        self.port = port
        self.timeout = timeout
        self.model_id = model_id
        self.proc: subprocess.Popen | None = None
        self.load_seconds = 0.0
        self.base = f"http://127.0.0.1:{port}"
        self._session = requests.Session()
        self._session.trust_env = False       # never send localhost traffic through a proxy

    def start(self) -> None:
        if not self.model_path.exists():
            raise LLMError(f"model file not found: {self.model_path}")
        exe = shutil.which(self.server_bin) or self.server_bin
        cmd = [exe, "-m", str(self.model_path), "-c", str(self.ctx), "-t", str(self.threads),
               "--host", "127.0.0.1", "--port", str(self.port), "--jinja", "-np", "1"]
        log.info("starting llama-server: %s", " ".join(cmd))
        t0 = time.monotonic()
        logf = open(os.environ.get("LLAMA_LOG", "/tmp/llama-server.log"), "ab")
        self.proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise LLMError(f"llama-server exited with code {self.proc.returncode}; see llama-server.log")
            try:
                r = self._session.get(self.base + "/health", timeout=5)
                if r.status_code == 200 and r.json().get("status") == "ok":
                    self.load_seconds = time.monotonic() - t0
                    return
            except (requests.RequestException, ValueError):
                pass
            time.sleep(2)
        raise LLMError("llama-server did not become ready within 10 minutes")

    def chat(self, system: str, user: str, *, max_tokens: int = 1200, temperature: float = 0.4,
             json_mode: bool = False) -> Completion:
        body = {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens, "temperature": temperature, "top_p": 0.9, "repeat_penalty": 1.08,
            "chat_template_kwargs": {"enable_thinking": False},
            "stream": False,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        t0 = time.monotonic()
        try:
            r = self._session.post(self.base + "/v1/chat/completions", json=body, timeout=self.timeout)
        except requests.RequestException as e:
            raise LLMError(f"llama-server request failed: {e}") from e
        if r.status_code != 200:
            raise LLMError(f"llama-server HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        text = strip_reasoning(data["choices"][0]["message"].get("content") or "")
        usage = data.get("usage", {})
        return Completion(text=text, prompt_tokens=usage.get("prompt_tokens", 0),
                          completion_tokens=usage.get("completion_tokens", 0),
                          seconds=time.monotonic() - t0, timings=data.get("timings", {}))

    def peak_rss_mb(self) -> float:
        try:
            for line in Path(f"/proc/{self.proc.pid}/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    return round(int(line.split()[1]) / 1024)
        except (OSError, AttributeError):
            pass
        return 0.0

    def close(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class MockBackend(Backend):
    """Deterministic stand-in used by tests and model-free dry runs.

    It writes an article only from fact sentences found in the prompt, so it can never introduce new
    facts. Its prose is plain; it exists to test the pipeline, not to publish.
    """
    name = "mock"

    def chat(self, system: str, user: str, *, max_tokens: int = 1200, temperature: float = 0.4,
             json_mode: bool = False) -> Completion:
        facts = re.findall(r"^\[(F\d+)\] (.+)$", user, re.M)
        if json_mode or "Return JSON" in user:
            title = re.search(r"^SOURCE TITLE: (.+)$", user, re.M)
            t = (title.group(1) if title else "Mining update").strip()
            t = t[:90]
            desc = facts[0][1] if facts else t
            desc = desc[:150].rsplit(" ", 1)[0] + "."
            return Completion(text=json.dumps({
                "title": t, "description": desc if len(desc) >= 80 else (desc + " Details and sources inside.")[:160],
                "tags": ["mining", "minerals"], "faqs": [],
                "image_alt": "Illustration for " + t[:60], "image_description": "Editorial illustration."}))
        sections = re.findall(r"^## (.+)$", user, re.M) or ["Background", "What the source says", "What it means"]
        body = []
        if facts:
            body.append(f"{facts[0][1]} [{facts[0][0]}]")
        per = max(1, (len(facts) - 1) // max(1, len(sections)))
        i = 1
        for sec in sections:
            body.append(f"\n## {sec}\n")
            chunk = facts[i:i + per] or facts[:1]
            for fid, text in chunk:
                body.append(f"{text} [{fid}]")
            i += per
        return Completion(text="\n\n".join(body))


def find_server_binary() -> str | None:
    for cand in (os.environ.get("LLAMA_SERVER"), "llama-server", str(Path.home() / "llama.cpp" / "llama-server")):
        if cand and (shutil.which(cand) or Path(cand).exists()):
            return cand
    return None
