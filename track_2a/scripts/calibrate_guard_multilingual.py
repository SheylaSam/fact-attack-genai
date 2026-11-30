"""Calibrate the guard of the lexical (BM25) index, the one the web app uses, for claims in German, French and Italian.

The search runs as in the agent: one index over the booklets of settings.LANGUAGES, each claim searched in its own
language (`search_votes(..., language=...)`). Votes are compared by their language-independent key `date#k`.
No Apertus, no LLM; the locked test split of the agent testset is never read.

Cases (neutral OST and holdout claims are left out: many concern content the booklet lacks, so their vote is not
findable by content and says nothing about the guard):
  ost      OST claims labelled entailment or contradiction, in all three languages
  holdout  holdout of 27 September 2026, labels 0 and 2
  dev      dev split of the agent testset (German; gold votes, ambiguous, without a vote)
  gk       data/genai/guard_calibration/cases.jsonl (German; ambiguous and without a vote)
Split as in calibrate_guard_extended.py: calibration = OST dev dates + dev + gk odd; check = OST test dates + holdout +
gk even. The thresholds are chosen on the calibration part with the same weighted cost; the check part is reported.

The BM25 scores are scaled so that rank 1 is 1.0, so a "none" threshold on the top score cannot work: none_below
stays None.

Usage (from track_2a/):
  ../.venv312/bin/python scripts/calibrate_guard_multilingual.py
"""
import itertools
import json
from datetime import date
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from calibrate_guard_extended import GK_PATH, HOLDOUT_PATH, RULE, WEIGHTS, _key, evaluate  # noqa: E402
from src import config, hf_dataset  # noqa: E402
from src.agent import settings  # noqa: E402
from src.agent.guard import Thresholds  # noqa: E402
from src.agent.lexical_index import GUARD_THRESHOLDS, LexicalSourceIndex  # noqa: E402
from src.agent.source_index import vote_key  # noqa: E402
from src.agent.testset import load_testset  # noqa: E402
from src.agent.tools import MAX_QUERY_CHARS, VOTE_CANDIDATES  # noqa: E402
from src.booklet_catalog import load_catalog  # noqa: E402

REPORT_PATH = Path(__file__).resolve().parents[1] / "results" / "genai" / "agent_guard_calibration_lexical.json"
HOLDOUT_KEYS = {"NI": "2026-09-27#1", "EI": "2026-09-27#2"}
GRID_MARGINS = (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5)
GRID_HITS_RATIOS = (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def load_cases(index: LexicalSourceIndex) -> list:
    titles = {(v.date, v.language, _norm(v.title)): vote_key(v.vote_id) for v in index.votes.values()}
    rows = hf_dataset.load_rows()
    test_dates = set(hf_dataset.split_dates([r["booklet_publish_date"] for r in rows]))
    cases = []
    for row in rows:
        if row["entailment_label"] not in (0, 2):
            continue
        key = titles.get((row["booklet_publish_date"], row["reference_language"], _norm(row["vote"])))
        if key is None:
            continue
        cases.append({"source": "ost", "split": "kontrolle" if row["booklet_publish_date"] in test_dates
                      else "kalibrierung", "id": row["id"], "language": row["claim_language"], "kind": "gold",
                      "gold": key, "votes": [key], "claim": row["claim"]})
    for row in map(json.loads, HOLDOUT_PATH.read_text(encoding="utf-8").splitlines()):
        if row["label"] not in (0, 2):
            continue
        key = HOLDOUT_KEYS[row["proposal"]]
        cases.append({"source": "holdout", "split": "kontrolle", "id": f"holdout-{row['n']:03d}",
                      "language": row["claim_language"], "kind": "gold", "gold": key, "votes": [key],
                      "claim": row["claim"]})
    for case in load_testset("dev"):  # never the test split
        if case.vote_id is None and case.kind not in ("mehrdeutig", "ohne_abstimmung"):
            continue
        votes = [vote_key(v) for v in ([case.vote_id] if case.vote_id else []) + list(case.ambiguous_with)]
        cases.append({"source": "dev", "split": "kalibrierung", "id": case.id, "language": "de",
                      "kind": case.kind if case.kind in ("mehrdeutig", "ohne_abstimmung") else "gold",
                      "gold": vote_key(case.vote_id) if case.vote_id else None, "votes": votes,
                      "claim": case.claim})
    for row in map(json.loads, GK_PATH.read_text(encoding="utf-8").splitlines()):
        cases.append({"source": "gk", "split": "kalibrierung" if int(row["id"][-2:]) % 2 else "kontrolle",
                      "id": row["id"], "language": "de", "kind": row["kind"], "gold": None,
                      "votes": [vote_key(v) for v in row["votes"]], "claim": row["claim"]})
    return cases


def grid(cases: list) -> list:
    return [evaluate(cases, Thresholds(m, r, None)) for m, r in itertools.product(GRID_MARGINS, GRID_HITS_RATIOS)]


def main() -> int:
    index = LexicalSourceIndex(load_catalog(config.DATA_DIR / "booklet_catalog.json"), config.BOOKLETS_DIR,
                               languages=settings.LANGUAGES)
    cases = load_cases(index)
    for case in cases:
        case["candidates"] = [
            {"vote_id": vote_key(c.vote.vote_id), "score": round(c.score, 6), "hits": c.hits}
            for c in index.search_votes(case["claim"][:MAX_QUERY_CHARS].strip(), k=VOTE_CANDIDATES,
                                        language=case["language"])]
    calibration = [c for c in cases if c["split"] == "kalibrierung"]
    check = [c for c in cases if c["split"] == "kontrolle"]
    points = grid(calibration)
    chosen = min(points, key=_key)
    chosen_t = Thresholds(chosen["score_margin"], chosen["min_hits_ratio"], None)

    def by(part, thresholds):
        groups = {}
        for c in part:
            groups.setdefault(f"{c['source']}/{c['language']}", []).append(c)
        return {name: evaluate(members, thresholds) for name, members in sorted(groups.items())}

    report = {
        "date": date.today().isoformat(), "index": "lexical (BM25)", "languages": list(settings.LANGUAGES),
        "rule": RULE, "weights": WEIGHTS,
        "counts": {name: {kind: sum(1 for c in part if c["kind"] == kind)
                          for kind in ("gold", "mehrdeutig", "ohne_abstimmung")}
                   for name, part in (("kalibrierung", calibration), ("kontrolle", check))},
        "current": {"score_margin": GUARD_THRESHOLDS.score_margin, "min_hits_ratio": GUARD_THRESHOLDS.min_hits_ratio},
        "chosen": chosen,
        "current_on_calibration": evaluate(calibration, GUARD_THRESHOLDS),
        "current_on_check": evaluate(check, GUARD_THRESHOLDS),
        "chosen_on_check": evaluate(check, chosen_t),
        "current_by_group_on_check": by(check, GUARD_THRESHOLDS),
        "chosen_by_group_on_check": by(check, chosen_t),
        "grid": sorted(points, key=_key),
        "cases": [{k: v for k, v in c.items() if k != "claim"} for c in cases],
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    keys = ("score_margin", "min_hits_ratio", "missed_ambiguous", "false_confidence", "unnecessary_questions",
            "missed_none", "n_gold", "n_rueckfragen_gold", "cost")
    print("Fälle:", json.dumps(report["counts"]))
    for name in ("current_on_calibration", "chosen", "current_on_check", "chosen_on_check"):
        print(f"{name:24}", {k: report[name][k] for k in keys})
    print("Kontrolle je Gruppe (heute -> gewählt):")
    for group, now in report["current_by_group_on_check"].items():
        new = report["chosen_by_group_on_check"][group]
        print(f"  {group:12} falsche Sicherheit {now['false_confidence']}->{new['false_confidence']}  "
              f"unnötige Rückfragen {now['unnecessary_questions']}->{new['unnecessary_questions']}  "
              f"verpasst mehrdeutig {now['missed_ambiguous']}->{new['missed_ambiguous']}  "
              f"Rückfragen {now['n_rueckfragen_gold']}->{new['n_rueckfragen_gold']} von {now['n_gold']}")
    print(f"Report: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
