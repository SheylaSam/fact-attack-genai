import unittest

from src.agent import settings
from src.agent.source_index import merge_languages, vote_key


def _found(score, hits):
    return {"score": score, "hits": hits}


class VoteKeyTest(unittest.TestCase):
    def test_same_vote_in_every_language_has_one_key(self):
        self.assertEqual(vote_key("2024-11-24_de#3"), "2024-11-24#3")
        self.assertEqual(vote_key("2024-11-24_fr#3"), "2024-11-24#3")
        self.assertEqual(vote_key("2024-11-24_it#3"), "2024-11-24#3")

    def test_whole_booklet_keeps_its_zero(self):
        self.assertEqual(vote_key("2020-02-09_de#0"), "2020-02-09#0")


class MergeLanguagesTest(unittest.TestCase):
    def test_one_entry_per_vote_with_summed_hits(self):
        ranked = [("2024-11-24_fr#3", _found(0.9, 4)), ("2024-11-24_de#3", _found(0.85, 6)),
                  ("2021-03-07_de#2", _found(0.8, 2))]
        merged = merge_languages(ranked)
        self.assertEqual([vote for vote, _ in merged], ["2024-11-24_fr#3", "2021-03-07_de#2"])
        self.assertEqual(merged[0][1]["hits"], 10)  # hits of the vote in both languages
        self.assertEqual(merged[0][1]["score"], 0.9)  # the best entry keeps its score

    def test_without_repeated_votes_nothing_changes(self):
        ranked = [("2021-03-07_de#2", _found(0.9, 3)), ("2024-11-24_de#1", _found(0.8, 1))]
        self.assertEqual(merge_languages(ranked), ranked)


class LanguagesTest(unittest.TestCase):
    def test_french_and_italian_claims_pass_the_language_gate(self):
        self.assertIn("fr", settings.LANGUAGES)
        self.assertIn("it", settings.LANGUAGES)


if __name__ == "__main__":
    unittest.main()
