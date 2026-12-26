"""A*/MCTS/hybrid search over the relation-pattern hypothesis space."""
from __future__ import annotations

import heapq
import math
import random
import time
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .graph import KnowledgeGraph
from .paths import PATH_BY_ID, PATHS_BY_HOP, PathPattern
from .ranker import Ranker
from .retrieval import RetrievalResult
from .semantic import LAST_ACTIONS, SemanticAnalysis


@dataclass
class ScoredCandidate:
    pattern: PathPattern
    score: float
    features: dict
    answers: frozenset[str] | None = None
    evidence: list[dict] | None = None
    source: set[str] = field(default_factory=set)

    def as_dict(self) -> dict:
        return {
            "id": self.pattern.id,
            "actions": list(self.pattern.actions),
            "chain": self.pattern.chain,
            "score": round(self.score, 4),
            "features": self.features,
            "answer_count": len(self.answers) if self.answers is not None else None,
            "sources": sorted(self.source),
        }


@dataclass
class SearchResult:
    method: str
    found: bool
    path: PathPattern | None
    answers: tuple[str, ...]
    score: float = 0.0
    confidence: dict = field(default_factory=dict)
    evidence: list[dict] = field(default_factory=list)
    candidates: list[ScoredCandidate] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    abstain_reason: str | None = None


class TrieNode:
    __slots__ = ("prefix", "children", "terminals", "max_score")

    def __init__(self, prefix: tuple[str, ...]):
        self.prefix = prefix
        self.children: dict[str, "TrieNode"] = {}
        self.terminals: list[ScoredCandidate] = []
        self.max_score = -1e9


def build_trie(candidates: Sequence[ScoredCandidate]) -> TrieNode:
    root = TrieNode(())
    for candidate in candidates:
        node = root
        for action in candidate.pattern.actions:
            child = node.children.get(action)
            if child is None:
                child = TrieNode(node.prefix + (action,))
                node.children[action] = child
            node = child
        node.terminals.append(candidate)
    return root


def annotate_trie_scores(node: TrieNode) -> float:
    best = max((c.score for c in node.terminals), default=-1e9)
    for child in node.children.values():
        best = max(best, annotate_trie_scores(child))
    node.max_score = best
    return best


class PathSearcher:
    def __init__(self, graph: KnowledgeGraph, ranker: Ranker):
        self.graph = graph
        self.ranker = ranker

    def _patterns(self, hop: int) -> list[PathPattern]:
        return list(PATHS_BY_HOP[hop])

    def _score(
        self,
        pattern: PathPattern,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
    ) -> ScoredCandidate:
        features = self.ranker.score_actions(
            pattern.actions, retrieval, analysis, pattern.hops
        )
        return ScoredCandidate(
            pattern=pattern,
            score=float(features["score"]),
            features=features,
        )

    def _verify(self, candidate: ScoredCandidate, entity: str) -> ScoredCandidate:
        if candidate.answers is None:
            candidate.answers = self.graph.reach(entity, candidate.pattern.actions)
        return candidate

    def _finalize(
        self,
        method: str,
        candidates: list[ScoredCandidate],
        stats: dict,
        entity: str,
        evidence_limit: int = 5,
    ) -> SearchResult:
        valid = [c for c in candidates if c.answers]
        if not valid:
            return SearchResult(
                method=method,
                found=False,
                path=None,
                answers=(),
                confidence={"top": 0.0, "margin": 0.0, "entropy": 0.0},
                stats=stats,
                abstain_reason="知识图谱中没有找到可执行的非空路径，系统拒绝猜测。",
            )
        valid.sort(key=lambda c: c.score, reverse=True)
        best = valid[0]
        valid_scores = [c.score for c in valid]
        confidence = self.ranker.confidence(valid_scores, temperature=1.0)
        answers = tuple(sorted(best.answers or ()))
        evidence = []
        if answers:
            chain = self.graph.find_chain(entity, best.pattern.actions, answers[0])
            evidence = chain or []
        stats["valid_paths"] = len(valid)
        return SearchResult(
            method=method,
            found=True,
            path=best.pattern,
            answers=answers,
            score=best.score,
            confidence=confidence,
            evidence=evidence,
            candidates=valid,
            stats=stats,
        )

    # ------------------------------------------------------------------
    # Exhaustive baseline
    # ------------------------------------------------------------------
    def bfs(
        self,
        question: str,
        entity: str,
        hop: int,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
    ) -> SearchResult:
        start = time.perf_counter()
        patterns = self._patterns(hop)
        candidates = []
        for pattern in patterns:
            candidate = self._score(pattern, retrieval, analysis)
            self._verify(candidate, entity)
            candidates.append(candidate)
        stats = {
            "leaves": len(patterns),
            "reach_calls": len(patterns),
            "expanded_nodes": len(patterns),
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
        return self._finalize("bfs", candidates, stats, entity)

    # ------------------------------------------------------------------
    # A*-style best-first search
    # ------------------------------------------------------------------
    def astar(
        self,
        question: str,
        entity: str,
        hop: int,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
        top_valid: int = 3,
    ) -> SearchResult:
        start = time.perf_counter()
        candidates = [
            self._score(pattern, retrieval, analysis) for pattern in self._patterns(hop)
        ]
        root = build_trie(candidates)
        annotate_trie_scores(root)
        # Max-heap of (f, id, node); f is the best leaf score underneath.
        heap: list[tuple[float, int, TrieNode]] = [(-root.max_score, 0, root)]
        counter = 1
        reach_calls = 0
        expanded = 0
        valid: list[ScoredCandidate] = []
        while heap and len(valid) < top_valid:
            negative_f, _, node = heapq.heappop(heap)
            expanded += 1
            if node.terminals:
                candidate = node.terminals[0]
                reach_calls += 1
                self._verify(candidate, entity)
                if candidate.answers:
                    valid.append(candidate)
            for child in node.children.values():
                heapq.heappush(heap, (-child.max_score, counter, child))
                counter += 1
        stats = {
            "leaves": len(candidates),
            "reach_calls": reach_calls,
            "expanded_nodes": expanded,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
        # If the top-3 verification cut missed a valid path, fall back to BFS.
        if not valid:
            result = self.bfs(question, entity, hop, retrieval, analysis)
            result.method = "astar"
            result.stats.update(
                {"reach_calls": reach_calls, "expanded_nodes": expanded}
            )
            return result
        # Keep the verified top candidates for the confidence calculation.
        return self._finalize("astar", valid, stats, entity)

    # ------------------------------------------------------------------
    # Guided MCTS
    # ------------------------------------------------------------------
    def mcts(
        self,
        question: str,
        entity: str,
        hop: int,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
        simulations: int = 40,
        exploration: float = 0.7,
        seed: int = 7,
    ) -> SearchResult:
        random.seed(seed)
        start = time.perf_counter()
        candidates = [
            self._score(pattern, retrieval, analysis) for pattern in self._patterns(hop)
        ]
        root = build_trie(candidates)
        parent: dict[int, TrieNode] = {}
        visits: dict[int, int] = {}
        values: dict[int, float] = {}
        children_of: dict[int, list[TrieNode]] = {}
        untried: dict[int, list[TrieNode]] = {}
        is_terminal: dict[int, bool] = {}

        def index(node: TrieNode) -> int:
            return id(node)

        def prepare(node: TrieNode) -> None:
            key = index(node)
            kids = list(node.children.values())
            children_of[key] = kids
            untried[key] = sorted(kids, key=lambda c: c.max_score if hasattr(c, "max_score") else 0.0)
            visits.setdefault(key, 0)
            values.setdefault(key, 0.0)
            is_terminal[key] = bool(node.terminals)
            for child in kids:
                parent[index(child)] = node
                prepare(child)

        # annotate scores and initialise
        annotate_trie_scores(root)
        parent[index(root)] = root
        prepare(root)
        eval_cache: dict[tuple[str, ...], tuple[frozenset[str], float]] = {}
        reach_calls = 0

        def evaluate(node: TrieNode) -> float:
            nonlocal reach_calls
            if not node.terminals:
                return -0.5
            candidate = node.terminals[0]
            key = candidate.pattern.actions
            if key not in eval_cache:
                reach_calls += 1
                answers = self.graph.reach(entity, key)
                candidate.answers = answers
                reward = candidate.score + (0.15 if answers else -0.35)
                eval_cache[key] = (answers, reward)
            return eval_cache[key][1]

        for _ in range(simulations):
            node = root
            path_nodes = [node]
            while not is_terminal[index(node)]:
                key = index(node)
                if untried[key]:
                    # Semantic prior orders the expansion queue.
                    node = untried[key].pop()
                    path_nodes.append(node)
                    continue
                children = children_of[key]
                if not children:
                    break
                log_n = math.log(max(1, visits[key]))
                node = max(
                    children,
                    key=lambda c: (
                        values[index(c)] / max(1, visits[index(c)])
                        + exploration
                        * math.sqrt(log_n / max(1, visits[index(c)]))
                    ),
                )
                path_nodes.append(node)
            reward = evaluate(node)
            for visited in reversed(path_nodes):
                key = index(visited)
                visits[key] += 1
                values[key] += reward

        terminal_nodes = [
            child for child in _all_nodes(root) if is_terminal[index(child)] and visits[index(child)] > 0
        ]
        if not terminal_nodes:
            result = self.bfs(question, entity, hop, retrieval, analysis)
            result.method = "mcts"
            return result
        best_node = max(
            terminal_nodes,
            key=lambda node: values[index(node)] / max(1, visits[index(node)]),
        )
        best = best_node.terminals[0]
        self._verify(best, entity)
        candidates = [best]
        stats = {
            "leaves": len(candidates),
            "reach_calls": reach_calls,
            "expanded_nodes": sum(1 for n in _all_nodes(root) if visits[index(n)] > 0),
            "simulations": simulations,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
        return self._finalize("mcts", candidates, stats, entity)

    # ------------------------------------------------------------------
    # Hybrid and calibrated full method
    # ------------------------------------------------------------------
    def hybrid(
        self,
        question: str,
        entity: str,
        hop: int,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
    ) -> SearchResult:
        start = time.perf_counter()
        astar_result = self.astar(question, entity, hop, retrieval, analysis)
        mcts_result = self.mcts(question, entity, hop, retrieval, analysis)
        pool: dict[tuple[str, ...], ScoredCandidate] = {}
        for candidate in astar_result.candidates:
            pool[candidate.pattern.actions] = candidate
        for candidate in mcts_result.candidates:
            if candidate.pattern.actions in pool:
                existing = pool[candidate.pattern.actions]
                existing.source = existing.source | {"astar", "mcts"}
            else:
                candidate.source = {"mcts"}
                pool[candidate.pattern.actions] = candidate
        candidates = list(pool.values())
        stats = {
            "leaves": len(PATHS_BY_HOP[hop]),
            "reach_calls": astar_result.stats.get("reach_calls", 0)
            + mcts_result.stats.get("reach_calls", 0),
            "expanded_nodes": astar_result.stats.get("expanded_nodes", 0)
            + mcts_result.stats.get("expanded_nodes", 0),
            "simulations": mcts_result.stats.get("simulations", 0),
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
        return self._finalize("hybrid", candidates, stats, entity)

    def full(
        self,
        question: str,
        entity: str,
        hop: int,
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
    ) -> SearchResult:
        result = self.hybrid(question, entity, hop, retrieval, analysis)
        result.method = "full"
        if result.found:
            # Evidence gate: low-confidence, structurally unsupported answers
            # are turned into an explicit "insufficient evidence" response.
            if result.confidence.get("top", 0.0) < 0.15:
                return SearchResult(
                    method="full",
                    found=False,
                    path=None,
                    answers=(),
                    confidence=result.confidence,
                    stats=result.stats,
                    abstain_reason="路径置信度过低，系统拒绝在证据不足时给出答案。",
                )
            # On one-hop questions the target type is especially reliable and
            # the path is fully determined by it.  Refuse a known-entity but
            # unsupported premise (e.g. "release year of [actor]").
            if (
                hop == 1
                and analysis.target
                and result.path is not None
                and result.path.actions[-1]
                not in LAST_ACTIONS.get(analysis.target, set())
            ):
                return SearchResult(
                    method="full",
                    found=False,
                    path=None,
                    answers=(),
                    confidence=result.confidence,
                    stats=result.stats,
                    abstain_reason="问题要求的答案类型在单跳证据中不存在，系统拒绝使用其他关系替代回答。",
                )
        return result


def _all_nodes(root: TrieNode) -> list[TrieNode]:
    nodes: list[TrieNode] = []
    stack = [root]
    while stack:
        node = stack.pop()
        nodes.append(node)
        stack.extend(node.children.values())
    return nodes
