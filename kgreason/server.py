"""Standard-library local web server for the one-click demo."""
from __future__ import annotations

import json
import mimetypes
import random
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .pipeline import ReasoningSystem
from .paths import PATH_LIBRARY

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = Path(__file__).resolve().parent / "ui"


class DemoServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, system: ReasoningSystem):
        super().__init__(address, DemoHandler)
        self.system = system
        self.metrics_cache: dict[str, Any] | None = None
        self.ga_cache: dict[str, Any] | None = None
        self.llm_cache: dict[str, Any] = self._load_llm_cache()

    def _load_llm_cache(self) -> dict[str, Any]:
        path = ROOT / "artifacts" / "llm_cache.json"
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def metrics(self) -> dict[str, Any]:
        if self.metrics_cache is None:
            path = ROOT / "artifacts" / "metrics.json"
            if path.exists():
                self.metrics_cache = json.loads(path.read_text(encoding="utf-8"))
            else:
                self.metrics_cache = {}
        return self.metrics_cache

    def ga(self) -> dict[str, Any]:
        if self.ga_cache is None:
            path = ROOT / "artifacts" / "ga_trace.json"
            if path.exists():
                self.ga_cache = json.loads(path.read_text(encoding="utf-8"))
            else:
                self.ga_cache = {}
        return self.ga_cache

    def llm_status(self) -> dict[str, Any]:
        from .llm import LLMGuide

        guide = LLMGuide()
        return {
            "available": guide.available,
            "provider": guide.provider,
            "cache_size": len(self.llm_cache),
            "mode": "live"
            if guide.available
            else ("offline-cache" if self.llm_cache else "disabled"),
        }


class DemoHandler(BaseHTTPRequestHandler):
    server: DemoServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        if self.path.startswith("/api/"):
            print(f"[api] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

    # ------------------------------------------------------------------
    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif path.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif path.suffix == ".html":
            mime = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    # ------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        system = self.server.system

        if path in ("/", "/index.html"):
            return self._send_file(UI_DIR / "index.html")
        if path == "/styles.css":
            return self._send_file(UI_DIR / "styles.css")
        if path == "/app.js":
            return self._send_file(UI_DIR / "app.js")
        if path == "/favicon.svg":
            return self._send_file(UI_DIR / "favicon.svg")

        if path == "/api/health":
            stats = system.dataset.stats()
            return self._send_json(
                {
                    "status": "ok",
                    "name": "KG-HybridReasoner",
                    "version": "1.0.0",
                    "kb": stats,
                    "examples": len(system.dataset.demo_queries()),
                    "paths": len(PATH_LIBRARY),
                    "fewshot": len(system.dataset.fewshot_examples()),
                    "llm": self.server.llm_status(),
                    "python": f"{__import__('sys').version_info.major}.{__import__('sys').version_info.minor}",
                }
            )

        if path == "/api/examples":
            return self._send_json(system.dataset.demo_queries())

        if path == "/api/random":
            query = urllib.parse.parse_qs(parsed.query)
            try:
                hop = int(query.get("hop", ["2"])[0])
            except ValueError:
                hop = 2
            hop = hop if hop in (1, 2, 3) else 2
            questions = system.dataset.test_questions(hop)
            q = random.choice(questions)
            return self._send_json(
                {
                    "question": q.text,
                    "hop": hop,
                    "gold": list(q.answers[:8]),
                    "answer_count": len(q.answers),
                    "source": q.source,
                }
            )

        if path == "/api/metrics":
            return self._send_json(self.server.metrics())

        if path == "/api/ga":
            return self._send_json(self.server.ga())

        if path == "/api/llm":
            return self._send_json(self.server.llm_status())

        return self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            return self.send_error(HTTPStatus.NOT_FOUND)
        try:
            payload = self._read_json()
        except Exception:
            return self._send_json({"error": "invalid JSON"}, status=400)

        system = self.server.system
        question = str(payload.get("question", "")).strip()
        hop = payload.get("hop")
        if hop in ("", "auto", None):
            hop = None
        else:
            try:
                hop = int(hop)
            except (TypeError, ValueError):
                hop = None
        method = str(payload.get("method", "full"))
        entity = payload.get("entity")
        if not question:
            return self._send_json({"error": "question is empty"}, status=400)
        if entity is not None:
            entity = str(entity).strip() or None

        try:
            if parsed.path == "/api/infer":
                result = system.infer(
                    question,
                    hop=hop,
                    method=method,
                    entity=entity,
                    answer_limit=60,
                )
                result["llm_hint"] = self._llm_hint(question)
                return self._send_json(result)
            if parsed.path == "/api/infer_all":
                result = system.infer_all(
                    question, hop=hop, entity=entity, answer_limit=80
                )
                result["llm_hint"] = self._llm_hint(question)
                return self._send_json(result)
        except Exception as exc:  # keep the demo server alive on bad input
            return self._send_json(
                {"error": f"{type(exc).__name__}: {exc}"}, status=500
            )
        return self.send_error(HTTPStatus.NOT_FOUND)

    def _llm_hint(self, question: str) -> dict | None:
        return self.server.llm_cache.get(question)


def create_server(port: int = 8765, root: str | Path = ROOT) -> DemoServer:
    system = ReasoningSystem(root)
    return DemoServer(("127.0.0.1", port), system)
