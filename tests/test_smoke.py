"""Smoke tests for the standard-library demo and search stack."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kgreason.paths import PATH_LIBRARY  # noqa: E402
from kgreason.pipeline import ReasoningSystem  # noqa: E402


class SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.system = ReasoningSystem(ROOT)

    def test_path_library(self):
        self.assertEqual(len(PATH_LIBRARY), 54)
        self.assertEqual(sum(p.hops == 1 for p in PATH_LIBRARY), 18)
        self.assertEqual(sum(p.hops == 2 for p in PATH_LIBRARY), 21)
        self.assertEqual(sum(p.hops == 3 for p in PATH_LIBRARY), 15)

    def test_three_hop_answer_with_evidence(self):
        result = self.system.infer(
            "who directed movies for the writer of [Permanent Vacation]",
            hop=3,
            method="full",
            answer_limit=1000,
        )
        self.assertTrue(result["found"])
        self.assertIn("Jim Jarmusch", result["answers"])
        self.assertTrue(result["evidence"])
        self.assertEqual(result["path"]["actions"], ["+written_by", "-written_by", "+directed_by"])

    def test_unknown_entity_abstains(self):
        result = self.system.infer(
            "what does [Zorblax Unknown] appear in", hop=1, method="full"
        )
        self.assertFalse(result["found"])
        self.assertIn("不在知识图谱", result["abstain_reason"])

    def test_single_hop_unsupported_attribute_abstains(self):
        result = self.system.infer(
            "what is the release year of [Tom Hanks]", hop=1, method="full"
        )
        self.assertFalse(result["found"])

    def test_all_methods_return(self):
        result = self.system.infer_all(
            "the actor of [Ruby Cairo] also starred in which films", hop=2
        )
        self.assertEqual(set(result["results"]), {"bfs", "astar", "mcts", "hybrid", "full"})
        self.assertTrue(result["results"]["full"]["found"])


if __name__ == "__main__":
    unittest.main()
