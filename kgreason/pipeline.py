"""High-level inference service used by the CLI and the web demo."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .data import Dataset, clean_question, extract_entity
from .paths import PATH_BY_ID, path_to_dict
from .ranker import Ranker, RankerWeights
from .retrieval import PathRetriever, RetrievalResult
from .search import PathSearcher, SearchResult
from .semantic import SemanticAnalysis, analyze_question


class ReasoningSystem:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.dataset = Dataset(self.root)
        self.graph = self.dataset.graph
        self.retriever = PathRetriever(self.dataset)
        self.weights = self._load_weights()
        self.ranker = Ranker(self.graph, self.weights)
        self.searcher = PathSearcher(self.graph, self.ranker)

    def _load_weights(self) -> RankerWeights:
        weight_path = self.root / "artifacts" / "weights.json"
        if weight_path.exists():
            with weight_path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            return RankerWeights(
                retrieval=float(data.get("retrieval", 1.0)),
                target=float(data.get("target", 1.0)),
                bridge=float(data.get("bridge", 1.0)),
                direction=float(data.get("direction", 0.5)),
            )
        return RankerWeights()

    def resolve_hop(self, retrieval: RetrievalResult, hop: int | None) -> int:
        if hop in (1, 2, 3):
            return hop
        if retrieval.top_path:
            return len(retrieval.top_path)
        return 3

    def retrieve(self, question: str) -> RetrievalResult:
        return self.retriever.retrieve(question)

    def infer(
        self,
        question: str,
        hop: int | None = None,
        method: str = "full",
        entity: str | None = None,
        answer_limit: int = 60,
    ) -> dict:
        method = method.lower()
        if method not in {"bfs", "astar", "mcts", "hybrid", "full"}:
            raise ValueError(f"unknown method: {method}")
        entity = entity or extract_entity(question, self.graph)
        if not entity:
            return self._empty_response(
                question, hop, method, "无法识别问题中的主题实体。请使用 [实体] 标出。"
            )
        if entity not in self.graph.entities:
            return self._empty_response(
                question, hop, method, f"实体“{entity}”不在知识图谱中，无法提供证据。"
            )

        retrieval = self.retrieve(question)
        hop = self.resolve_hop(retrieval, hop)
        analysis = analyze_question(question, entity, self.graph, hop)

        if method == "bfs":
            result = self.searcher.bfs(question, entity, hop, retrieval, analysis)
        elif method == "astar":
            result = self.searcher.astar(question, entity, hop, retrieval, analysis)
        elif method == "mcts":
            result = self.searcher.mcts(question, entity, hop, retrieval, analysis)
        elif method == "hybrid":
            result = self.searcher.hybrid(question, entity, hop, retrieval, analysis)
        else:
            result = self.searcher.full(question, entity, hop, retrieval, analysis)

        return self._pack(
            question,
            entity,
            hop,
            method,
            retrieval,
            analysis,
            result,
            answer_limit=answer_limit,
        )

    def infer_all(
        self,
        question: str,
        hop: int | None = None,
        entity: str | None = None,
        answer_limit: int = 60,
    ) -> dict:
        entity = entity or extract_entity(question, self.graph)
        if not entity:
            return {
                "question": question,
                "found": False,
                "error": "无法识别问题中的主题实体。请使用 [实体] 标出。",
                "results": {},
            }
        if entity not in self.graph.entities:
            return {
                "question": question,
                "found": False,
                "error": f"实体“{entity}”不在知识图谱中。",
                "results": {},
            }
        retrieval = self.retrieve(question)
        hop = self.resolve_hop(retrieval, hop)
        analysis = analyze_question(question, entity, self.graph, hop)
        outputs = {}
        for method in ("bfs", "astar", "mcts", "hybrid", "full"):
            if method == "bfs":
                result = self.searcher.bfs(question, entity, hop, retrieval, analysis)
            elif method == "astar":
                result = self.searcher.astar(question, entity, hop, retrieval, analysis)
            elif method == "mcts":
                result = self.searcher.mcts(question, entity, hop, retrieval, analysis)
            elif method == "hybrid":
                result = self.searcher.hybrid(question, entity, hop, retrieval, analysis)
            else:
                result = self.searcher.full(question, entity, hop, retrieval, analysis)
            outputs[method] = self._pack(
                question,
                entity,
                hop,
                method,
                retrieval,
                analysis,
                result,
                answer_limit=answer_limit,
            )
        return {
            "question": question,
            "entity": entity,
            "hop": hop,
            "found": any(v["found"] for v in outputs.values()),
            "results": outputs,
        }

    # ------------------------------------------------------------------
    def _pack(
        self,
        question: str,
        entity: str,
        hop: int,
        method: str,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
        result: SearchResult,
        answer_limit: int = 60,
    ) -> dict:
        candidates = []
        for candidate in result.candidates[:8]:
            data = candidate.as_dict()
            data["path"] = {
                "id": candidate.pattern.id,
                "actions": list(candidate.pattern.actions),
                "chain": candidate.pattern.chain,
                "description": candidate.pattern.description,
            }
            candidates.append(data)
        path_data = None
        if result.path is not None:
            path_data = path_to_dict(result.path.actions)
        if result.found and result.path is not None:
            path_data = {
                "id": result.path.id,
                "actions": list(result.path.actions),
                "chain": result.path.chain,
                "description": result.path.description,
            }
        return {
            "question": question,
            "clean_question": clean_question(question),
            "entity": entity,
            "entity_kind": self.graph.entity_kind(entity),
            "hop": hop,
            "method": method,
            "found": result.found,
            "answer_count": len(result.answers),
            "answers": list(result.answers[:answer_limit]),
            "answers_truncated": len(result.answers) > answer_limit,
            "path": path_data,
            "evidence": result.evidence,
            "score": round(result.score, 4),
            "confidence": result.confidence,
            "search": result.stats,
            "candidates": candidates,
            "abstain_reason": result.abstain_reason,
            "semantic": analysis.as_dict(hop),
            "retrieval": {
                "top_template": retrieval.top_template,
                "top_path": list(retrieval.top_path) if retrieval.top_path else None,
                "contrastive_gap": round(retrieval.contrastive_gap, 4),
                "neighbors": retrieval.neighbors,
                "hop_scores": {str(k): round(v, 4) for k, v in retrieval.hop_scores.items()},
            },
            "weights": self.ranker.weights.as_dict(),
        }

    def _empty_response(
        self, question: str, hop: int | None, method: str, error: str
    ) -> dict:
        return {
            "question": question,
            "entity": None,
            "hop": hop,
            "method": method,
            "found": False,
            "answer_count": 0,
            "answers": [],
            "answers_truncated": False,
            "path": None,
            "evidence": [],
            "score": 0.0,
            "confidence": {"top": 0.0, "margin": 0.0, "entropy": 0.0},
            "search": {},
            "candidates": [],
            "abstain_reason": error,
            "semantic": {},
            "retrieval": {},
            "weights": self.ranker.weights.as_dict(),
        }
