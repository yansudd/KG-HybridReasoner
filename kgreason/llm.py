"""Optional language-model semantic guide.

The default offline demo does not need a language model.  Two adapters are
provided:

* an OpenAI-compatible chat-completions endpoint (set ``KG_LLM_API_KEY``);
* a local llama.cpp server (set ``KG_LLM_LOCAL_URL``).

Prompts use a small number of in-context examples and ask for a compact
BRIDGE/TARGET plan.  The deterministic parser remains the main guide; the LLM
plan is used as a fallback and as a calibration signal.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from typing import Any

DEFAULT_LOCAL_URL = "http://127.0.0.1:8788"
DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"

PROMPT_TEMPLATE = """You label the relation plan of a movie question.
The bracketed entity is the start entity.
bridge is the role of the person that connects movie subgraphs: ACTOR, DIRECTOR, WRITER, or NONE.
target is the final answer type: MOVIE, ACTOR, DIRECTOR, WRITER, YEAR, GENRE, LANGUAGE, TAG, RATING, VOTES.
Examples:
Q: what genres are the movies acted by [Tygh Runyan] in
A:
BRIDGE=ACTOR
TARGET=GENRE
Q: who directed films that share actors with the film [Last Passenger]
A:
BRIDGE=ACTOR
TARGET=DIRECTOR
Q: who wrote movies for the director of [Permanent Vacation]
A:
BRIDGE=DIRECTOR
TARGET=WRITER
Q: the movies starred by [Amy Acker] were released in which years
A:
BRIDGE=ACTOR
TARGET=YEAR
Q: what is the release year of [Darkness]
A:
BRIDGE=NONE
TARGET=YEAR
Now label:
Q: {question}
A:
"""

VALID_TARGETS = {
    "MOVIE",
    "ACTOR",
    "DIRECTOR",
    "WRITER",
    "YEAR",
    "GENRE",
    "LANGUAGE",
    "TAG",
    "RATING",
    "VOTES",
}
VALID_BRIDGES = {"ACTOR", "DIRECTOR", "WRITER", "NONE"}


@dataclass
class LLMPlan:
    target: str | None
    bridge: str | None
    raw: str
    provider: str
    latency_ms: float


def parse_plan(text: str) -> tuple[str | None, str | None]:
    bridge = target = None
    bridge_match = re.search(r"BRIDGE\s*=\s*(ACTOR|DIRECTOR|WRITER|NONE)", text, re.I)
    if bridge_match:
        bridge = bridge_match.group(1).upper()
        if bridge == "NONE":
            bridge = None
    target_match = re.search(
        r"TARGET\s*=\s*(MOVIE|ACTOR|DIRECTOR|WRITER|YEAR|GENRE|LANGUAGE|TAG|RATING|VOTES)",
        text,
        re.I,
    )
    if target_match:
        target = target_match.group(1).upper()
    return target, bridge


def _post_json(url: str, payload: dict, headers: dict | None = None) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


class LLMGuide:
    def __init__(self):
        self.local_url = os.environ.get("KG_LLM_LOCAL_URL", "").strip()
        self.openai_key = os.environ.get("KG_LLM_API_KEY", "").strip()
        self.openai_base = os.environ.get(
            "KG_LLM_BASE_URL", DEFAULT_OPENAI_BASE
        ).rstrip("/")
        self.openai_model = os.environ.get("KG_LLM_MODEL", "gpt-4o-mini")

    @property
    def provider(self) -> str | None:
        if self.openai_key:
            return "openai-compatible"
        if self.local_url:
            return "llama.cpp"
        return None

    @property
    def available(self) -> bool:
        return self.provider is not None

    def plan(self, question: str) -> LLMPlan | None:
        if self.openai_key:
            return self._plan_openai(question)
        if self.local_url:
            return self._plan_local(question)
        return None

    def _plan_local(self, question: str) -> LLMPlan | None:
        import time

        prompt = PROMPT_TEMPLATE.format(question=question)
        start = time.perf_counter()
        try:
            data = _post_json(
                self.local_url.rstrip("/") + "/completion",
                {
                    "prompt": prompt,
                    "n_predict": 16,
                    "temperature": 0.0,
                    "top_k": 1,
                    "stop": ["\nQ:", "\n\n"],
                    "cache_prompt": True,
                },
            )
        except Exception:
            return None
        raw = str(data.get("content", ""))
        target, bridge = parse_plan(raw)
        return LLMPlan(
            target=target,
            bridge=bridge,
            raw=raw,
            provider="llama.cpp",
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
        )

    def _plan_openai(self, question: str) -> LLMPlan | None:
        import time

        prompt = PROMPT_TEMPLATE.format(question=question)
        start = time.perf_counter()
        try:
            data = _post_json(
                self.openai_base + "/chat/completions",
                {
                    "model": self.openai_model,
                    "temperature": 0.0,
                    "max_tokens": 40,
                    "messages": [
                        {
                            "role": "system",
                            "content": "Return only BRIDGE=... and TARGET=... lines.",
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
                headers={"Authorization": f"Bearer {self.openai_key}"},
            )
        except Exception:
            return None
        raw = ""
        try:
            raw = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            pass
        target, bridge = parse_plan(raw)
        return LLMPlan(
            target=target,
            bridge=bridge,
            raw=raw,
            provider="openai-compatible",
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
        )
