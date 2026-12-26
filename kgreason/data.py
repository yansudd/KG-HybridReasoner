"""Data loading and MetaQA question utilities."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from .graph import KnowledgeGraph
from .paths import PATH_LIBRARY

_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_CLEAN_RE = re.compile(r"[^a-z0-9\[\] ]")


@dataclass
class Question:
    text: str
    entity: str
    answers: tuple[str, ...]
    hop: int | None = None
    template: str = ""
    source: str = ""

    @property
    def answer_set(self) -> frozenset[str]:
        return frozenset(self.answers)

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "entity": self.entity,
            "answers": list(self.answers),
            "hop": self.hop,
            "template": self.template,
            "source": self.source,
        }


@dataclass
class FewShotExample:
    text: str
    entity: str
    answers: tuple[str, ...]
    hop: int
    path: tuple[str, ...]
    template: str

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "entity": self.entity,
            "answers": list(self.answers),
            "hop": self.hop,
            "path": list(self.path),
            "template": self.template,
        }


def normalize_template(text: str) -> str:
    """Replace the marked entity with ``[ENT]`` and normalise punctuation."""
    lower = text.lower()
    lower = _BRACKET_RE.sub("[ENT]", lower)
    lower = _CLEAN_RE.sub(" ", lower)
    return " ".join(lower.split())


def clean_question(text: str) -> str:
    """Remove brackets while keeping the entity text visible."""
    return _BRACKET_RE.sub(lambda m: m.group(1), text).strip()


def extract_entity(text: str, graph: KnowledgeGraph | None = None) -> str | None:
    """Extract the bracketed topic entity, or match a KB entity in free text.

    Free-text matching uses token boundaries and ignores very short/common
    strings; otherwise a harmless name such as ``AI`` would match inside
    ``OpenAI`` and silently create a false premise.
    """
    match = _BRACKET_RE.search(text)
    if match:
        return match.group(1).strip()
    if graph is None:
        return None
    stopwords = {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "what",
        "which",
        "who",
        "when",
        "where",
        "why",
        "how",
        "movie",
        "film",
        "films",
        "movies",
        "actor",
        "actors",
        "director",
        "writer",
        "year",
        "years",
        "genre",
        "language",
    }
    candidates = sorted(graph.entities, key=len, reverse=True)
    for entity in candidates:
        if len(entity) < 3 or entity.lower() in stopwords:
            continue
        pattern = re.compile(
            r"(?<![A-Za-z0-9])" + re.escape(entity) + r"(?![A-Za-z0-9])",
            flags=re.IGNORECASE,
        )
        if pattern.search(text):
            return entity
    return None


def parse_qa_line(line: str, hop: int | None = None, source: str = "") -> Question:
    text, answer_text = line.rstrip("\n").split("\t", 1)
    match = _BRACKET_RE.search(text)
    if not match:
        raise ValueError(f"question has no bracketed entity: {text!r}")
    answers = tuple(a for a in answer_text.split("|") if a)
    return Question(
        text=text,
        entity=match.group(1).strip(),
        answers=answers,
        hop=hop,
        template=normalize_template(text),
        source=source,
    )


def load_questions(path: str | Path, hop: int | None = None) -> list[Question]:
    path = Path(path)
    questions: list[Question] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                questions.append(parse_qa_line(line, hop=hop, source=path.name))
    return questions


def write_jsonl(path: str | Path, rows: Iterable[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: str | Path) -> list[dict]:
    rows: list[dict] = []
    with Path(path).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    return rows


class Dataset:
    """Repository for the included MetaQA files and generated few-shot split."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.data_dir = self.root / "data" / "metaqa"
        self.artifacts_dir = self.root / "artifacts"
        self.graph = KnowledgeGraph(self.data_dir / "kb.txt")

    def test_questions(self, hop: int) -> list[Question]:
        return load_questions(self.data_dir / f"qa_test_{hop}hop.txt", hop=hop)

    def dev_questions(self, hop: int) -> list[Question]:
        return load_questions(self.data_dir / f"qa_dev_{hop}hop.txt", hop=hop)

    def fewshot_examples(self) -> list[FewShotExample]:
        rows = read_jsonl(self.data_dir / "fewshot_train.jsonl")
        examples: list[FewShotExample] = []
        for row in rows:
            examples.append(
                FewShotExample(
                    text=row["text"],
                    entity=row["entity"],
                    answers=tuple(row.get("answers", [])),
                    hop=int(row["hop"]),
                    path=tuple(row["path"]),
                    template=row["template"],
                )
            )
        return examples

    def demo_queries(self) -> list[dict]:
        path = self.data_dir / "demo_queries.json"
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def stats(self) -> dict:
        stats = self.graph.stats()
        stats["paths"] = len(PATH_LIBRARY)
        stats["test_sizes"] = {
            f"{hop}-hop": len(self.test_questions(hop)) for hop in (1, 2, 3)
        }
        return stats

    def label_questions(self, questions: Sequence[Question]) -> list[Question]:
        """Attach the best answer-set matching path label (used for analysis)."""
        from .paths import PATHS_BY_HOP

        for q in questions:
            if q.hop is None:
                continue
            best_path = None
            best_f1 = -1.0
            for pattern in PATHS_BY_HOP[q.hop]:
                got = self.graph.reach(q.entity, pattern.actions)
                inter = len(got & q.answer_set)
                f1 = (
                    2 * inter / (len(got) + len(q.answer_set))
                    if (got or q.answer_set)
                    else 1.0
                )
                if f1 > best_f1:
                    best_f1 = f1
                    best_path = pattern.actions
            setattr(q, "gold_path", best_path)
            setattr(q, "label_f1", best_f1)
        return list(questions)
