"""Scoring and calibration for candidate relation paths."""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Iterable, Sequence

from .graph import KnowledgeGraph
from .retrieval import RetrievalResult
from .semantic import SemanticAnalysis, path_features


@dataclass
class RankerWeights:
    retrieval: float = 1.0
    target: float = 1.0
    bridge: float = 1.0
    direction: float = 0.5

    def as_dict(self) -> dict:
        return asdict(self)


DEFAULT_WEIGHTS = RankerWeights()

RELATION_CUES = {
    "starred_actors": ("actor", "actress", "starred", "starring", "acted", "appear", "co-star"),
    "directed_by": ("director", "directed", "directs"),
    "written_by": ("writer", "wrote", "written", "screenwriter"),
    "release_year": ("year", "when", "release", "date"),
    "has_genre": ("genre", "type"),
    "in_language": ("language", "spoken"),
    "has_tags": ("tag", "about", "describe"),
    "has_imdb_rating": ("rating", "rated"),
    "has_imdb_votes": ("votes",),
}


class Ranker:
    def __init__(self, graph: KnowledgeGraph, weights: RankerWeights | None = None):
        self.graph = graph
        self.weights = weights or DEFAULT_WEIGHTS

    def score_actions(
        self,
        actions: Sequence[str],
        retrieval: RetrievalResult,
        analysis: SemanticAnalysis,
        hop: int,
    ) -> dict:
        ret = retrieval.scores.get(tuple(actions), 0.0)
        features = path_features(tuple(actions), analysis, hop)
        score = (
            self.weights.retrieval * ret
            + self.weights.target * features["target"]
            + self.weights.bridge * features["bridge"]
            + self.weights.direction * features["direction"]
        )
        return {
            "score": round(score, 6),
            "retrieval": round(ret, 6),
            **features,
        }

    def lexical_score(self, question: str, actions: Sequence[str]) -> float:
        """A keyword-only baseline that does not use retrieval or parsed roles."""
        text = question.lower()
        score = 0.0
        for action in actions:
            cues = RELATION_CUES.get(action[1:], ())
            if any(cue in text for cue in cues):
                score += 1.0
        return score

    @staticmethod
    def softmax(scores: Sequence[float], temperature: float = 1.0) -> list[float]:
        if not scores:
            return []
        temperature = max(0.05, temperature)
        maximum = max(scores)
        exps = [math.exp((s - maximum) / temperature) for s in scores]
        total = sum(exps)
        return [e / total for e in exps]

    @staticmethod
    def confidence(scores: Sequence[float], temperature: float = 1.0) -> dict:
        probs = Ranker.softmax(scores, temperature=temperature)
        if not probs:
            return {"top": 0.0, "margin": 0.0, "entropy": 0.0}
        ordered = sorted(probs, reverse=True)
        top = ordered[0]
        second = ordered[1] if len(ordered) > 1 else 0.0
        entropy = -sum(p * math.log(p) for p in probs if p > 0)
        entropy = entropy / math.log(len(probs)) if len(probs) > 1 else 0.0
        return {
            "top": round(top, 4),
            "margin": round(top - second, 4),
            "entropy": round(entropy, 4),
        }
