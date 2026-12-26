"""Build the deterministic few-shot split used in the paper/demo.

Usage:
    python scripts/prepare_data.py --train-dir .work/MetaQA-zip

The full MetaQA files are large, so the repository ships the generated
``fewshot_train.jsonl``; this script documents and reproduces its construction.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kgreason.data import (  # noqa: E402
    load_questions,
    normalize_template,
    parse_qa_line,
    write_jsonl,
)
from kgreason.graph import KnowledgeGraph  # noqa: E402
from kgreason.paths import PATH_LIBRARY, PATHS_BY_HOP  # noqa: E402
from kgreason.semantic import LAST_ACTIONS, target_type  # noqa: E402

SELECTED_TEMPLATES_PER_PATH = 5
EXAMPLES_PER_TEMPLATE = 20


def best_path(graph: KnowledgeGraph, question, hop: int):
    best = None
    best_score = -1.0
    best_f1 = -1.0
    answer_set = question.answer_set
    target = target_type(question.text)
    allowed = LAST_ACTIONS.get(target or "", set())
    for pattern in PATHS_BY_HOP[hop]:
        got = graph.reach(question.entity, pattern.actions)
        inter = len(got & answer_set)
        f1 = (
            2 * inter / (len(got) + len(answer_set))
            if (got or answer_set)
            else 1.0
        )
        # When two paths return the same answer set (e.g. a director who also
        # wrote the film), prefer the path whose final relation matches the
        # surface target type.
        score = f1 + (0.001 if pattern.actions[-1] in allowed else 0.0)
        if score > best_score:
            best_score = score
            best_f1 = f1
            best = pattern.actions
    return best, best_f1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-dir", required=True, type=Path)
    parser.add_argument("--root", default=str(ROOT), type=Path)
    args = parser.parse_args()

    root = args.root.resolve()
    graph = KnowledgeGraph(root / "data" / "metaqa" / "kb.txt")
    rng = random.Random(42)

    rows = []
    selected_templates: dict[str, list[str]] = collections.defaultdict(list)
    heldout_templates: dict[str, list[str]] = collections.defaultdict(list)
    counts: dict[str, int] = collections.Counter()

    for hop in (1, 2, 3):
        train_path = args.train_dir / f"qa_train_{hop}hop.txt"
        groups: dict[str, list[str]] = collections.defaultdict(list)
        with train_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                question = parse_qa_line(line, hop=hop)
                groups[question.template].append(line)
        counts[f"{hop}hop_total"] = sum(len(v) for v in groups.values())
        counts[f"{hop}hop_templates"] = len(groups)

        template_labels: dict[str, tuple[str, ...]] = {}
        for template, lines in groups.items():
            samples = rng.sample(lines, min(3, len(lines)))
            candidates = []
            for line in samples:
                question = parse_qa_line(line, hop=hop)
                path, f1 = best_path(graph, question, hop)
                candidates.append((f1, path))
            candidates.sort(reverse=True)
            template_labels[template] = candidates[0][1]

        per_path: dict[tuple[str, ...], list[str]] = collections.defaultdict(list)
        for template, path in template_labels.items():
            per_path[path].append(template)

        for path, templates in per_path.items():
            templates.sort()
            rng.shuffle(templates)
            chosen = templates[:SELECTED_TEMPLATES_PER_PATH]
            unseen = templates[SELECTED_TEMPLATES_PER_PATH:]
            for template in chosen:
                selected_templates[f"{hop}hop"].append(template)
                for line in rng.sample(
                    groups[template],
                    min(EXAMPLES_PER_TEMPLATE, len(groups[template])),
                ):
                    question = parse_qa_line(line, hop=hop)
                    rows.append(
                        {
                            "text": question.text,
                            "entity": question.entity,
                            "answers": list(question.answers),
                            "hop": hop,
                            "path": list(path),
                            "template": template,
                        }
                    )
            for template in unseen:
                heldout_templates[f"{hop}hop"].append(template)

    out_dir = root / "data" / "metaqa"
    write_jsonl(out_dir / "fewshot_train.jsonl", rows)
    (out_dir / "fewshot_templates.json").write_text(
        json.dumps(
            {
                "selected": selected_templates,
                "heldout": heldout_templates,
                "summary": {
                    "examples": len(rows),
                    "path_patterns": len(PATH_LIBRARY),
                    "selected_per_path": SELECTED_TEMPLATES_PER_PATH,
                    "examples_per_template": EXAMPLES_PER_TEMPLATE,
                    **counts,
                },
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (out_dir / "path_library.json").write_text(
        json.dumps([p.as_dict() for p in PATH_LIBRARY], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"wrote {len(rows)} few-shot examples")
    for hop in (1, 2, 3):
        n_templates = len(selected_templates[f"{hop}hop"])
        print(
            f"{hop}-hop: {n_templates} selected templates, "
            f"{len(heldout_templates[f'{hop}hop'])} held-out templates"
        )


if __name__ == "__main__":
    main()
