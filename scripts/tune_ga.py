"""Tune the four ranker weights with a small genetic algorithm.

The search/ranking logic is intentionally kept simple: a chromosome contains
``[retrieval, target, bridge, direction]``.  Chromosomes are evaluated on a
fixed development sample and the best one is written to artifacts/weights.json.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kgreason.paths import PATHS_BY_HOP  # noqa: E402
from kgreason.pipeline import ReasoningSystem  # noqa: E402

GENE_NAMES = ["retrieval", "target", "bridge", "direction"]
LOW = 0.05
HIGH = 2.0
POPULATION = 24
GENERATIONS = 18
ELITE = 2
TOURNAMENT = 3
MUTATION = 0.18
CROSSOVER = 0.85


def clamp(value: float) -> float:
    return max(LOW, min(HIGH, value))


def dominance(weights: list[float]) -> float:
    ret, target, bridge, direction = weights
    return 1.0 * ret + 1.0 * target + 0.9 * bridge + 0.3 * direction


def evaluate(weights: list[float], queries: list[dict]) -> tuple[float, float]:
    em = 0.0
    f1_sum = 0.0
    for query in queries:
        candidates = query["candidates"]
        best = max(
            candidates,
            key=lambda c: (
                weights[0] * c["features"]["retrieval"]
                + weights[1] * c["features"]["target"]
                + weights[2] * c["features"]["bridge"]
                + weights[3] * c["features"]["direction"]
            ),
        )
        gold = query["gold"]
        predicted = best["answers"]
        intersection = len(predicted & gold)
        if predicted == gold:
            em += 1.0
        f1_sum += (
            2 * intersection / (len(predicted) + len(gold))
            if (predicted or gold)
            else 1.0
        )
    n = max(1, len(queries))
    return em / n, f1_sum / n


def tournament(population: list[list[float]], fitnesses: list[float]) -> list[float]:
    contenders = random.sample(list(range(len(population))), TOURNAMENT)
    best = max(contenders, key=lambda i: fitnesses[i])
    return population[best][:]


def crossover(a: list[float], b: list[float]) -> tuple[list[float], list[float]]:
    if random.random() > CROSSOVER:
        return a[:], b[:]
    cut = random.randint(1, len(a) - 1)
    return a[:cut] + b[cut:], b[:cut] + a[cut:]


def mutate(chromosome: list[float]) -> list[float]:
    result = chromosome[:]
    for i in range(len(result)):
        if random.random() < MUTATION:
            result[i] = clamp(result[i] + random.gauss(0.0, 0.28))
    return result


def load_eval_data(system: ReasoningSystem, per_hop: int = 300, seed: int = 1234) -> list[dict]:
    """Pre-compute features and verified answers for a development sample."""
    rng = random.Random(seed)
    instances: list[dict] = []
    for hop in (1, 2, 3):
        questions = system.dataset.dev_questions(hop)
        sample = rng.sample(questions, min(per_hop, len(questions)))
        for question in sample:
            retrieval = system.retriever.retrieve(question.text)
            from kgreason.semantic import analyze_question

            analysis = analyze_question(question.text, question.entity, system.graph, hop)
            candidates = []
            for pattern in PATHS_BY_HOP[hop]:
                answers = system.graph.reach(question.entity, pattern.actions)
                if not answers:
                    continue
                scored = system.ranker.score_actions(
                    pattern.actions, retrieval, analysis, hop
                )
                candidates.append(
                    {
                        "actions": pattern.actions,
                        "features": {
                            "retrieval": scored["retrieval"],
                            "target": scored["target"],
                            "bridge": scored["bridge"],
                            "direction": scored["direction"],
                        },
                        "answers": frozenset(answers),
                    }
                )
            if candidates:
                instances.append(
                    {
                        "hop": hop,
                        "entity": question.entity,
                        "candidates": candidates,
                        "gold": question.answer_set,
                    }
                )
    return instances


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-hop", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--generations", type=int, default=GENERATIONS)
    parser.add_argument(
        "--seed-default",
        action="store_true",
        help="include the hand-set default as an initial individual",
    )
    args = parser.parse_args()

    random.seed(args.seed)
    root = Path(__file__).resolve().parents[1]
    system = ReasoningSystem(root)
    queries = load_eval_data(system, per_hop=args.per_hop, seed=args.seed)
    print(f"evaluation queries: {len(queries)}")

    base = [1.0, 1.0, 1.0, 0.5]
    base_em, base_f1 = evaluate(base, queries)
    population = []
    if args.seed_default:
        population.append(base)
    while len(population) < POPULATION:
        population.append([clamp(random.uniform(LOW, HIGH)) for _ in GENE_NAMES])

    trace = []
    best_weights = base[:]
    best_fitness = -1.0
    for generation in range(args.generations):
        fitnesses = []
        for chromosome in population:
            em, f1 = evaluate(chromosome, queries)
            fitnesses.append(em + 0.15 * f1)
        order = sorted(range(len(population)), key=lambda i: fitnesses[i], reverse=True)
        if fitnesses[order[0]] > best_fitness:
            best_fitness = fitnesses[order[0]]
            best_weights = population[order[0]][:]
        trace.append(
            {
                "generation": generation,
                "best_fitness": round(fitnesses[order[0]], 5),
                "mean_fitness": round(sum(fitnesses) / len(fitnesses), 5),
                "best_em": round(evaluate(population[order[0]], queries)[0], 5),
                "best_weights": [round(v, 4) for v in population[order[0]]],
            }
        )
        print(
            f"gen {generation:02d} fitness={fitnesses[order[0]]:.4f} "
            f"weights={[round(v, 2) for v in population[order[0]]]}"
        )
        next_population = [population[i][:] for i in order[:ELITE]]
        while len(next_population) < POPULATION:
            parent_a = tournament(population, fitnesses)
            parent_b = tournament(population, fitnesses)
            child_a, child_b = crossover(parent_a, parent_b)
            next_population.append(mutate(child_a))
            if len(next_population) < POPULATION:
                next_population.append(mutate(child_b))
        population = next_population

    em, f1 = evaluate(best_weights, queries)
    payload = {
        "retrieval": round(best_weights[0], 6),
        "target": round(best_weights[1], 6),
        "bridge": round(best_weights[2], 6),
        "direction": round(best_weights[3], 6),
    }
    (root / "artifacts").mkdir(exist_ok=True)
    (root / "artifacts" / "weights.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    (root / "artifacts" / "ga_trace.json").write_text(
        json.dumps(
            {
                "seed": args.seed,
                "population": POPULATION,
                "generations": args.generations,
                "evaluation_queries": len(queries),
                "baseline": {
                    "em": round(base_em, 5),
                    "f1": round(base_f1, 5),
                    "weights": [round(v, 6) for v in base],
                },
                "best": {"em": round(em, 5), "f1": round(f1, 5)},
                "weights": payload,
                "trace": trace,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("best", payload, "EM", em, "F1", f1)


if __name__ == "__main__":
    main()
