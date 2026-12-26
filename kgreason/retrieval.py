"""Few-shot, contrastive TF-IDF retrieval over path prototypes."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

from .data import Dataset, FewShotExample, normalize_template
from .paths import PATH_BY_ID, PATH_LIBRARY

CONTRASTIVE_NEGATIVE_WEIGHT = 0.2

SYNONYMS = {
    "actor": "ACTOR",
    "actors": "ACTOR",
    "actress": "ACTOR",
    "actresses": "ACTOR",
    "starred": "ACTOR",
    "starring": "ACTOR",
    "star": "ACTOR",
    "stars": "ACTOR",
    "acted": "ACTOR",
    "act": "ACTOR",
    "acts": "ACTOR",
    "appear": "ACTOR",
    "appears": "ACTOR",
    "appeared": "ACTOR",
    "appearing": "ACTOR",
    "co-starred": "ACTOR",
    "co-stars": "ACTOR",
    "director": "DIRECTOR",
    "directors": "DIRECTOR",
    "directed": "DIRECTOR",
    "directing": "DIRECTOR",
    "directs": "DIRECTOR",
    "direct": "DIRECTOR",
    "writer": "WRITER",
    "writers": "WRITER",
    "wrote": "WRITER",
    "written": "WRITER",
    "screenwriter": "WRITER",
    "screenwriters": "WRITER",
    "movie": "MOVIE",
    "movies": "MOVIE",
    "film": "MOVIE",
    "films": "MOVIE",
    "genre": "GENRE",
    "genres": "GENRE",
    "type": "GENRE",
    "types": "GENRE",
    "language": "LANGUAGE",
    "languages": "LANGUAGE",
    "spoken": "LANGUAGE",
    "year": "YEAR",
    "years": "YEAR",
    "release": "YEAR",
    "released": "YEAR",
    "releases": "YEAR",
    "date": "YEAR",
    "dates": "YEAR",
    "when": "YEAR",
    "same": "JOIN",
    "share": "JOIN",
    "shares": "JOIN",
    "shared": "JOIN",
    "together": "JOIN",
    "also": "JOIN",
}


@dataclass
class Prototype:
    path: tuple[str, ...]
    hop: int
    template: str
    vector: dict[str, float]
    norm: float


@dataclass
class RetrievalResult:
    scores: dict[tuple[str, ...], float]
    raw_scores: dict[tuple[str, ...], float]
    hop_scores: dict[int, float]
    neighbors: list[dict]
    top_template: str
    top_path: tuple[str, ...] | None
    contrastive_gap: float


def canonical_tokens(template: str) -> list[str]:
    tokens = template.split()
    result: list[str] = []
    for token in tokens:
        if token in ("[ent]", "ent"):
            result.append("[ENT]")
        else:
            result.append(SYNONYMS.get(token, token))
    return result


def _vector(tokens: Sequence[str], idf: dict[str, float]) -> dict[str, float]:
    tf = Counter(tokens)
    return {t: (1.0 + math.log(c)) * idf.get(t, 1.0) for t, c in tf.items()}


def _cosine(a: dict[str, float], b: dict[str, float], na: float, nb: float) -> float:
    if na <= 0 or nb <= 0:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items()) / (na * nb)


class PathRetriever:
    def __init__(self, dataset: Dataset):
        self.dataset = dataset
        examples = dataset.fewshot_examples()
        prototype_map: dict[tuple[tuple[str, ...], str], Prototype] = {}
        for example in examples:
            template = example.template or normalize_template(example.text)
            key = (example.path, template)
            prototype_map.setdefault(
                key,
                Prototype(
                    path=example.path,
                    hop=example.hop,
                    template=template,
                    vector={},
                    norm=0.0,
                ),
            )

        # TF-IDF is estimated on unique prototypes, not on duplicated examples.
        documents = [canonical_tokens(p.template) for p in prototype_map.values()]
        df: Counter[str] = Counter()
        for doc in documents:
            df.update(set(doc))
        n_docs = max(1, len(documents))
        self.idf = {
            token: math.log((n_docs + 1) / (count + 1)) + 1.0
            for token, count in df.items()
        }
        self.prototypes: list[Prototype] = []
        for prototype, tokens in zip(prototype_map.values(), documents):
            vector = _vector(tokens, self.idf)
            norm = math.sqrt(sum(v * v for v in vector.values()))
            self.prototypes.append(
                Prototype(
                    path=prototype.path,
                    hop=prototype.hop,
                    template=prototype.template,
                    vector=vector,
                    norm=norm,
                )
            )
        self.by_path: dict[tuple[str, ...], list[tuple[Prototype, int]]] = defaultdict(list)
        for idx, prototype in enumerate(self.prototypes):
            self.by_path[prototype.path].append((prototype, idx))

    @property
    def prototype_count(self) -> int:
        return len(self.prototypes)

    def retrieve(self, question: str) -> RetrievalResult:
        template = normalize_template(question)
        tokens = canonical_tokens(template)
        query = _vector(tokens, self.idf)
        qnorm = math.sqrt(sum(v * v for v in query.values()))

        sims: list[float] = []
        for prototype in self.prototypes:
            sims.append(
                _cosine(query, prototype.vector, qnorm, prototype.norm)
            )

        path_scores: dict[tuple[str, ...], float] = defaultdict(float)
        hop_scores: dict[int, float] = defaultdict(float)
        for idx, similarity in enumerate(sims):
            prototype = self.prototypes[idx]
            if similarity > path_scores[prototype.path]:
                path_scores[prototype.path] = similarity
            hop_scores[prototype.hop] = max(hop_scores[prototype.hop], similarity)

        # Contrastive reweighting: a candidate class must beat the strongest
        # competing class by a margin, not merely have a high absolute match.
        adjusted: dict[tuple[str, ...], float] = {}
        for path, score in path_scores.items():
            rival = max(
                (other for name, other in path_scores.items() if name != path),
                default=0.0,
            )
            adjusted[path] = max(
                0.0, score - CONTRASTIVE_NEGATIVE_WEIGHT * rival
            )
        max_score = max(adjusted.values()) if adjusted else 0.0
        normalized = {
            path: (score / max_score if max_score > 0 else 0.0)
            for path, score in adjusted.items()
        }

        order = sorted(range(len(sims)), key=lambda i: sims[i], reverse=True)
        top = order[0] if order else None
        top_path = self.prototypes[top].path if top is not None else None
        top_similarity = sims[top] if top is not None else 0.0

        # A contrastive view: positive retrieval vs. best competing class.
        rival = 0.0
        if top_path is not None:
            for path, score in path_scores.items():
                if path != top_path:
                    rival = max(rival, score)
        contrastive_gap = top_similarity - rival

        neighbors = [
            {
                "template": self.prototypes[i].template,
                "path": list(self.prototypes[i].path),
                "hop": self.prototypes[i].hop,
                "similarity": round(float(sims[i]), 4),
            }
            for i in order[:5]
        ]

        return RetrievalResult(
            scores=normalized,
            raw_scores=dict(path_scores),
            hop_scores=dict(hop_scores),
            neighbors=neighbors,
            top_template=template,
            top_path=top_path,
            contrastive_gap=float(contrastive_gap),
        )

    def score_actions(self, result: RetrievalResult, actions: Sequence[str]) -> float:
        return float(result.scores.get(tuple(actions), 0.0))
