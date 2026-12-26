"""Optional evaluation of the LLM semantic-plan adapter.

Requires a running local llama.cpp server (set KG_LLM_LOCAL_URL) or an
OpenAI-compatible endpoint (set KG_LLM_API_KEY).  The deterministic parser is
still used for the main paper results.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kgreason.llm import LLMGuide  # noqa: E402
from kgreason.paths import PATHS_BY_HOP  # noqa: E402
from kgreason.semantic import LAST_ACTIONS, ROLE_TO_RELATION, target_type  # noqa: E402

TARGET_FROM_ACTION = {}
for target, actions in LAST_ACTIONS.items():
    for action in actions:
        TARGET_FROM_ACTION[action] = target


def unique_path(system, question, hop: int):
    hits = [
        pattern
        for pattern in PATHS_BY_HOP[hop]
        if system.graph.reach(question.entity, pattern.actions) == question.answer_set
    ]
    if len(hits) != 1:
        return None
    return hits[0]


def bridge_from_actions(actions) -> str | None:
    if not actions:
        return None
    first = actions[0]
    for role, rel in ROLE_TO_RELATION.items():
        if rel == first[1:]:
            return role
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-hop", type=int, default=100)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    from kgreason.pipeline import ReasoningSystem

    system = ReasoningSystem(ROOT)
    guide = LLMGuide()
    if not guide.available:
        raise SystemExit(
            "No LLM configured. Set KG_LLM_LOCAL_URL or KG_LLM_API_KEY first."
        )
    rng = random.Random(args.seed)
    records = []
    for hop in (2, 3):
        questions = []
        for q in system.dataset.test_questions(hop):
            path = unique_path(system, q, hop)
            if path is not None:
                questions.append((q, path))
        rng.shuffle(questions)
        for q, path in questions[: args.per_hop]:
            plan = guide.plan(q.text)
            if plan is None:
                continue
            true_target = TARGET_FROM_ACTION.get(path.actions[-1])
            true_bridge = bridge_from_actions(path.actions) if hop >= 2 else None
            parser_target = target_type(q.text)
            parser_bridge = None
            from kgreason.semantic import bridge_role

            parser_bridge = bridge_role(q.text)
            records.append(
                {
                    "hop": hop,
                    "question": q.text,
                    "true_target": true_target,
                    "true_bridge": true_bridge,
                    "llm_target": plan.target,
                    "llm_bridge": plan.bridge,
                    "parser_target": parser_target,
                    "parser_bridge": parser_bridge,
                    "latency_ms": plan.latency_ms,
                    "target_ok": plan.target == true_target,
                    "bridge_ok": (plan.bridge or None) == true_bridge,
                    "joint_ok": (plan.target == true_target)
                    and ((plan.bridge or None) == true_bridge),
                }
            )
    n = max(1, len(records))
    by_hop = {}
    for hop in (2, 3):
        rows = [r for r in records if r["hop"] == hop]
        by_hop[str(hop)] = {
            "n": len(rows),
            "target_accuracy": round(
                sum(r["target_ok"] for r in rows) / max(1, len(rows)), 5
            ),
            "bridge_accuracy": round(
                sum(r["bridge_ok"] for r in rows) / max(1, len(rows)), 5
            ),
            "joint_accuracy": round(
                sum(r["joint_ok"] for r in rows) / max(1, len(rows)), 5
            ),
            "avg_latency_ms": round(
                sum(r["latency_ms"] for r in rows) / max(1, len(rows)), 1
            ),
        }
    payload = {
        "provider": guide.provider,
        "samples": len(records),
        "overall": {
            "target_accuracy": round(sum(r["target_ok"] for r in records) / n, 5),
            "bridge_accuracy": round(sum(r["bridge_ok"] for r in records) / n, 5),
            "joint_accuracy": round(sum(r["joint_ok"] for r in records) / n, 5),
            "avg_latency_ms": round(
                sum(r["latency_ms"] for r in records) / n, 1
            ),
        },
        "by_hop": by_hop,
        "records": records,
    }
    out = ROOT / "artifacts" / "llm_eval.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("wrote", out)
    print(json.dumps({k: payload[k] for k in ("provider", "samples", "overall", "by_hop")}, indent=2))


if __name__ == "__main__":
    main()
