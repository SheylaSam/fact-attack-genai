import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import calibrate_guard_extended as ext  # noqa: E402
from src.agent.guard import Thresholds  # noqa: E402


def _case(kind, candidates, gold=None, votes=()):
    return {"kind": kind, "gold": gold, "votes": list(votes),
            "candidates": [{"vote_id": v, "score": s, "hits": h} for v, s, h in candidates]}


class EvaluateTest(unittest.TestCase):
    def setUp(self):
        self.cases = [
            # gold at rank 1, a weak second within the margin: a question only without the hits criterion
            _case("gold", [("a", 0.90, 20), ("b", 0.895, 2)], gold="a", votes=["a"]),
            # wrong vote at rank 1, clearly ahead: false confidence for every grid point
            _case("gold", [("b", 0.90, 20), ("a", 0.85, 5)], gold="a", votes=["a"]),
            # truly ambiguous: close score and hits
            _case("mehrdeutig", [("a", 0.90, 15), ("b", 0.89, 14)], votes=["a", "b"]),
            # no vote, low top score
            _case("ohne_abstimmung", [("c", 0.84, 3), ("d", 0.83, 2)]),
        ]

    def test_counts(self):
        loose = ext.evaluate(self.cases, Thresholds(0.02, 0.0, None))
        self.assertEqual((loose["unnecessary_questions"], loose["false_confidence"], loose["missed_ambiguous"],
                          loose["missed_none"], loose["false_none"]), (1, 1, 0, 1, 0))
        strict = ext.evaluate(self.cases, Thresholds(0.02, 0.5, 0.85))
        self.assertEqual((strict["unnecessary_questions"], strict["false_confidence"], strict["missed_ambiguous"],
                          strict["missed_none"], strict["false_none"]), (0, 1, 0, 0, 0))

    def test_cost_uses_weights(self):
        point = ext.evaluate(self.cases, Thresholds(0.02, 0.0, None))
        self.assertEqual(point["cost"], 1 * 1 + 3 * 1 + 1 * 1)

    def test_choice_prefers_lowest_cost(self):
        chosen = min(ext.grid(self.cases), key=ext._key)
        self.assertEqual(chosen["cost"], 3)
        self.assertIsNotNone(chosen["none_below"])


if __name__ == "__main__":
    unittest.main()
