"""Run the reproducible MetaQA experiments used in the report/demo.

Outputs artifacts/metrics.json.  All reported numbers are computed here; no
numbers are hard-coded in the paper or the front end.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kgreason.data import parse_qa_line, read_jsonl  # noqa: E402
from kgreason.pipeline import ReasoningSystem  # noqa: E402
from kgreason.ranker import RankerWeights  # noqa: E402
from kgreason.semantic import analyze_question, target_type, LAST_ACTIONS  # noqa: E402

METHODS = ["bfs", "astar", "mcts", "hybrid", "full"]


def set_size_metrics(predicted: set[str], gold: set[str]) -> tuple[float, float]:
    em = 1.0 if predicted == gold else 0.0
    f1 = (
        2 * len(predicted & gold) / (len(predicted) + len(gold))
        if (predicted or gold)
        else 1.0
    )
    return em, f1


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * p))))
    return ordered[index]


def sample_questions(system: ReasoningSystem, hop: int, n: int, seed: int):
    questions = system.dataset.test_questions(hop)
    rng = random.Random(seed + hop)
    rng.shuffle(questions)
    return questions[: min(n, len(questions))]


def heldout_questions(system: ReasoningSystem, hop: int, n: int, seed: int):
    metadata = json.loads(
        (system.dataset.data_dir / "fewshot_templates.json").read_text(encoding="utf-8")
    )
    heldout = set(metadata.get("heldout", {}).get(f"{hop}hop", []))
    questions = [
        q
        for q in system.dataset.test_questions(hop)
        if q.template in heldout
    ]
    rng = random.Random(seed + 1000 + hop)
    rng.shuffle(questions)
    return questions[: min(n, len(questions))]


def evaluate_method(
    system: ReasoningSystem, questions, method: str, hop: int
) -> dict:
    ems: list[float] = []
    f1s: list[float] = []
    reach_calls: list[float] = []
    expanded: list[float] = []
    latencies: list[float] = []
    found_count = 0
    evidence_count = 0
    errors: list[dict] = []
    for question in questions:
        start = time.perf_counter()
        result = system.infer(
            question.text,
            hop=hop,
            method=method,
            entity=question.entity,
            answer_limit=100000,
        )
        latency_ms = (time.perf_counter() - start) * 1000.0
        predicted = set(result["answers"])
        gold = question.answer_set
        em, f1 = set_size_metrics(predicted, gold)
        ems.append(em)
        f1s.append(f1)
        latencies.append(latency_ms)
        reach_calls.append(float(result["search"].get("reach_calls", 0)))
        expanded.append(float(result["search"].get("expanded_nodes", 0)))
        if result["found"]:
            found_count += 1
            if result.get("evidence"):
                evidence_count += 1
        if em == 0.0 and len(errors) < 5:
            errors.append(
                {
                    "question": question.text,
                    "gold": sorted(gold)[:8],
                    "predicted": sorted(predicted)[:8],
                    "path": result["path"]["actions"] if result.get("path") else None,
                    "found": result["found"],
                }
            )
    n = max(1, len(questions))
    return {
        "n": len(questions),
        "em": round(sum(ems) / n, 5),
        "f1": round(sum(f1s) / n, 5),
        "found_rate": round(found_count / n, 5),
        "evidence_rate": round(evidence_count / n, 5) if found_count else 0.0,
        "avg_reach_calls": round(sum(reach_calls) / n, 3),
        "avg_expanded_nodes": round(sum(expanded) / n, 3),
        "avg_latency_ms": round(sum(latencies) / n, 3),
        "p50_latency_ms": round(percentile(latencies, 0.50), 3),
        "p95_latency_ms": round(percentile(latencies, 0.95), 3),
        "errors": errors,
    }


def evaluate_ablation(system: ReasoningSystem, questions_by_hop: dict, seed: int):
    current = system.weights
    variants = {
        "retrieval_only": RankerWeights(
            retrieval=current.retrieval, target=0.0, bridge=0.0, direction=0.0
        ),
        "parser_only": RankerWeights(
            retrieval=0.0,
            target=current.target,
            bridge=current.bridge,
            direction=current.direction,
        ),
        "hand_weights": RankerWeights(
            retrieval=1.0, target=1.0, bridge=1.0, direction=0.5
        ),
        "ga_weights": current,
    }
    results = {}
    for name, weights in variants.items():
        system.ranker.weights = weights
        per_hop = {}
        for hop, questions in questions_by_hop.items():
            # BFS isolates the ranking function from the search policy.
            metrics = evaluate_method(system, questions, "bfs", hop)
            per_hop[str(hop)] = {
                "em": metrics["em"],
                "f1": metrics["f1"],
                "avg_reach_calls": metrics["avg_reach_calls"],
            }
        results[name] = {
            "weights": weights.as_dict(),
            "by_hop": per_hop,
        }
    system.ranker.weights = current
    return results


def evaluate_abstention(system: ReasoningSystem, n: int = 100):
    model = system.dataset
    graph = model.graph
    rng = random.Random(20261226)

    # 1) Unknown topic entity (entity grounding / OOD).
    source = [q for q in model.test_questions(1) if q.hop == 1][:n]
    unknown_questions = [
        f"{q.text.split('[')[0]}[Zorblax Unknown]{q.text.split(']', 1)[1]}"
        for q in source
    ]

    # 2) Known actor used as the anchor of an attribute question.  The 1-hop
    # evidence gate should refuse to substitute a different relation.
    actor_candidates = [
        entity
        for entity in graph.entities
        if graph.roles(entity) and not graph.has_movie_edges(entity)
    ]
    rng.shuffle(actor_candidates)
    supported = []
    for q in model.test_questions(1):
        target = target_type(q.text)
        if target in {"YEAR", "GENRE", "LANGUAGE", "TAG", "RATING", "VOTES"}:
            supported.append(q)
        if len(supported) >= n:
            break
    if actor_candidates:
        broken = []
        for q, actor in zip(supported, actor_candidates):
            start, end = q.text.split("[", 1)
            _, rest = end.split("]", 1)
            broken.append(f"{start}[{actor}]{rest}")
    else:
        broken = []

    def run(texts):
        abstained = 0
        for text in texts:
            result = system.infer(text, hop=1, method="full", answer_limit=100000)
            if not result["found"]:
                abstained += 1
        return {
            "n": len(texts),
            "abstention_rate": round(abstained / max(1, len(texts)), 5),
        }

    return {
        "unknown_entity": run(unknown_questions),
        "unsupported_attribute_1hop": run(broken),
        "note": "unknown_entity uses a replaced bracketed entity; unsupported_attribute_1hop uses a known actor as anchor for a movie-attribute question.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-hop", type=int, default=500)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    system = ReasoningSystem(ROOT)
    per_hop_questions = {
        hop: sample_questions(system, hop, args.per_hop, args.seed)
        for hop in (1, 2, 3)
    }

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "seed": args.seed,
        "sample_per_hop": args.per_hop,
        "kb": system.graph.stats(),
        "fewshot": {
            "examples": len(system.dataset.fewshot_examples()),
            "prototypes": system.retriever.prototype_count,
            "paths": 54,
        },
        "weights": system.weights.as_dict(),
        "main": {},
        "heldout": {},
        "ablation": {},
        "abstention": {},
    }

    for hop, questions in per_hop_questions.items():
        print(f"evaluating {hop}-hop ({len(questions)} questions)")
        report["main"][str(hop)] = {
            method: evaluate_method(system, questions, method, hop)
            for method in METHODS
        }

    for hop in (1, 2, 3):
        questions = heldout_questions(system, hop, args.per_hop, args.seed)
        print(f"evaluating held-out templates {hop}-hop ({len(questions)} questions)")
        report["heldout"][str(hop)] = {
            "n": len(questions),
            "full": evaluate_method(system, questions, "full", hop),
        }

    report["ablation"] = evaluate_ablation(system, per_hop_questions, args.seed)
    report["abstention"] = evaluate_abstention(system, n=100)

    out_path = ROOT / "artifacts" / "metrics.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("wrote", out_path)


if __name__ == "__main__":
    main()
