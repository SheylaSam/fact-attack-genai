"""Recalibrate the guard thresholds on more data than the dev split, with a separate check split.

Only the local index and the E5 encoder are used: no Apertus, no LLM. The locked test split is never read.

Sources (German claims only: the agent searches German booklets, and the guard acts on the claim's wording):
  - dev       the dev split of the locked testset (load_testset("dev")): gold votes, 2 ambiguous, 1 without a vote
  - ost       German claims of the OST dataset whose reference comes from a German booklet; gold vote by title
  - holdout   German claims of the 27 September 2026 holdout; gold vote by proposal
  - gk        data/genai/guard_calibration/cases.jsonl: hand-written ambiguous claims and claims without a vote
French and Italian claims are only reported (vote ranking quality), never used for the thresholds.

Split: calibration = dev + OST claims of the OST dev dates + gk cases with an odd number;
       check       = holdout + OST claims of the OST test dates (hf_dataset.split_dates) + gk cases with an even number.

Every grid point (score margin x hits ratio x none_below) is evaluated with `guard.assess` on stored rankings.

Usage (from track_2a/):
  ../.venv312/bin/python scripts/calibrate_guard_extended.py
"""
import argparse
from datetime import date
import itertools
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from typing import Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from calibrate_guard import open_search  # noqa: E402
from src import config, hf_dataset  # noqa: E402
from src.agent import guard  # noqa: E402
from src.agent.guard import Thresholds  # noqa: E402
from src.agent.testset import load_testset  # noqa: E402

GK_PATH = config.DATA_DIR / "genai" / "guard_calibration" / "cases.jsonl"
HOLDOUT_PATH = config.DATA_DIR / "holdout_2026-09-27" / "claims.jsonl"
HOLDOUT_VOTES = {"NI": "2026-09-27_de#1", "EI": "2026-09-27_de#2"}
REPORT_PATH = Path(__file__).resolve().parents[1] / "results" / "genai" / "agent_guard_calibration_extended.json"

GRID_MARGINS = (0.005, 0.0075, 0.01, 0.0125, 0.015, 0.0175, 0.02, 0.025)
GRID_HITS_RATIOS = (0.0, 0.25, 0.4, 0.5, 0.6, 0.7, 0.8)
GRID_NONE_BELOW = (None, 0.84, 0.845, 0.85, 0.855, 0.86, 0.865)
CURRENT = Thresholds(0.01, 0.0, None)

# Weights of the selection cost. A missed ambiguity lets the agent guess a vote, a false "keine" withholds a verdict on
# an answerable claim, false confidence judges on a wrong vote: each weighs as much as three unnecessary questions.
# A missed "keine" costs one: the agent then asks back or judges "nicht belegt" (no verdict on a wrong vote in B1).
WEIGHTS = {"missed_ambiguous": 3, "false_none": 3, "false_confidence": 3, "unnecessary_questions": 1,
           "missed_none": 1}
RULE = ("Gewählt wird auf dem Kalibrierungsteil der Gitterpunkt mit den kleinsten gewichteten Kosten "
        "(3 × verpasste Mehrdeutigkeit + 3 × falsches «keine» + 3 × falsche Sicherheit + 1 × unnötige Rückfrage "
        "+ 1 × verpasstes «keine»); bei Gleichstand der kleinere Abstand, das kleinere Trefferverhältnis und die "
        "kleinere none_below-Schwelle (None zuerst). Der Kontrollteil wird nur berichtet.")


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def _vote_titles() -> Dict[tuple, str]:
    """(date, normalized title) -> vote id, from the manifest of the persisted index."""
    manifests = sorted(settings_index_dir().glob("*/votes.json"))
    if not manifests:
        raise SystemExit("Kein Agentenindex gefunden: zuerst scripts/build_agent_index.py ausführen.")
    votes = json.loads(manifests[-1].read_text(encoding="utf-8"))["votes"]
    return {(v["date"], _norm(v["title"])): v["vote_id"] for v in votes}


def settings_index_dir() -> Path:
    from src.agent import settings
    return Path(settings.INDEX_DIR)


def load_cases() -> List[dict]:
    """Every case with its source, split, kind, language, gold vote and the votes of an ambiguous claim."""
    cases: List[dict] = []
    for case in load_testset("dev"):  # the only way to the testset; never the test split
        if case.vote_id is None and case.kind not in ("mehrdeutig", "ohne_abstimmung"):
            continue
        votes = ([case.vote_id] if case.vote_id else []) + list(case.ambiguous_with)
        cases.append({"source": "dev", "split": "kalibrierung", "id": case.id, "language": "de",
                      "kind": case.kind if case.kind in ("mehrdeutig", "ohne_abstimmung") else "gold",
                      "gold": case.vote_id, "votes": votes, "claim": case.claim})

    titles = _vote_titles()
    rows = hf_dataset.load_rows()
    test_dates = set(hf_dataset.split_dates([r["booklet_publish_date"] for r in rows]))
    for row in rows:
        if row["reference_language"] != "de":
            continue
        vote_id = titles.get((row["booklet_publish_date"], _norm(row["vote"])))
        if vote_id is None:  # the vote is missing from the index (2022-09-25: AHV additional financing)
            continue
        cases.append({"source": "ost", "split": "kontrolle" if row["booklet_publish_date"] in test_dates
                      else "kalibrierung", "id": row["id"], "language": row["claim_language"], "kind": "gold",
                      "gold": vote_id, "votes": [vote_id], "claim": row["claim"]})

    for row in map(json.loads, HOLDOUT_PATH.read_text(encoding="utf-8").splitlines()):
        vote_id = HOLDOUT_VOTES[row["proposal"]]
        cases.append({"source": "holdout", "split": "kontrolle", "id": f"holdout-{row['n']:03d}",
                      "language": row["claim_language"], "kind": "gold", "gold": vote_id, "votes": [vote_id],
                      "claim": row["claim"]})

    for row in map(json.loads, GK_PATH.read_text(encoding="utf-8").splitlines()):
        number = int(row["id"][-2:])
        cases.append({"source": "gk", "split": "kalibrierung" if number % 2 else "kontrolle", "id": row["id"],
                      "language": "de", "kind": row["kind"], "gold": None, "votes": row["votes"],
                      "claim": row["claim"]})
    return cases


def _assess(case: dict, thresholds: Thresholds) -> guard.Assessment:
    candidates = [SimpleNamespace(vote=SimpleNamespace(vote_id=c["vote_id"]), score=c["score"], hits=c["hits"])
                  for c in case["candidates"]]
    return guard.assess(candidates, thresholds)


def evaluate(cases: List[dict], thresholds: Thresholds) -> dict:
    counts = {key: 0 for key in WEIGHTS}
    totals = {"gold": 0, "mehrdeutig": 0, "ohne_abstimmung": 0, "rueckfragen_gold": 0}
    for case in cases:
        assessment = _assess(case, thresholds)
        totals[case["kind"]] += 1
        if case["kind"] == "mehrdeutig":
            if assessment.kind != "mehrdeutig" or not set(case["votes"]) <= set(assessment.close):
                counts["missed_ambiguous"] += 1
        elif case["kind"] == "ohne_abstimmung":
            if assessment.kind != "keine":
                counts["missed_none"] += 1
        else:
            if assessment.kind == "keine":
                counts["false_none"] += 1
            elif assessment.kind == "eindeutig" and assessment.top != case["gold"]:
                counts["false_confidence"] += 1
            elif assessment.kind == "mehrdeutig":
                totals["rueckfragen_gold"] += 1
                if assessment.top == case["gold"]:
                    counts["unnecessary_questions"] += 1
    cost = sum(WEIGHTS[key] * value for key, value in counts.items())
    return {"score_margin": thresholds.score_margin, "min_hits_ratio": thresholds.min_hits_ratio,
            "none_below": thresholds.none_below, **counts, **{f"n_{k}": v for k, v in totals.items()},
            "cost": cost}


def grid(cases: List[dict]) -> List[dict]:
    return [evaluate(cases, Thresholds(margin, ratio, none))
            for margin, ratio, none in itertools.product(GRID_MARGINS, GRID_HITS_RATIOS, GRID_NONE_BELOW)]


def _key(point: dict) -> tuple:
    none = point["none_below"]
    return (point["cost"], point["score_margin"], point["min_hits_ratio"], -1 if none is None else none)


def vote_ranking(cases: List[dict]) -> Dict[str, dict]:
    """Share of claims with a gold vote at rank 1 and among the candidates, per source and claim language."""
    report: Dict[str, dict] = {}
    for case in cases:
        if case["kind"] != "gold":
            continue
        ranked = [c["vote_id"] for c in case["candidates"]]
        entry = report.setdefault(f"{case['source']}/{case['language']}", {"n": 0, "top1": 0, "in_candidates": 0})
        entry["n"] += 1
        entry["top1"] += bool(ranked) and ranked[0] == case["gold"]
        entry["in_candidates"] += case["gold"] in ranked
    for entry in report.values():
        entry["top1_rate"] = round(entry["top1"] / entry["n"], 3)
        entry["in_candidates_rate"] = round(entry["in_candidates"] / entry["n"], 3)
    return dict(sorted(report.items()))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--output", type=Path, default=REPORT_PATH, help="Pfad des Reports.")
    args = parser.parse_args(argv)
    cases = load_cases()
    from src.agent.tools import MAX_QUERY_CHARS  # noqa: F401  (open_search cuts the claim like the tools)
    with open_search() as search:
        for case in cases:
            case["candidates"] = [{"vote_id": c.vote.vote_id, "score": round(c.score, 6), "hits": c.hits}
                                  for c in search(case["claim"])]
    german = [c for c in cases if c["language"] == "de"]
    calibration = [c for c in german if c["split"] == "kalibrierung"]
    check = [c for c in german if c["split"] == "kontrolle"]
    points = grid(calibration)
    chosen = min(points, key=_key)
    chosen_thresholds = Thresholds(chosen["score_margin"], chosen["min_hits_ratio"], chosen["none_below"])
    report = {
        "date": date.today().isoformat(),
        "rule": RULE,
        "weights": WEIGHTS,
        "counts": {split: {kind: sum(1 for c in part if c["kind"] == kind)
                           for kind in ("gold", "mehrdeutig", "ohne_abstimmung")}
                   for split, part in (("kalibrierung", calibration), ("kontrolle", check))},
        "chosen": chosen,
        "current_on_calibration": evaluate(calibration, CURRENT),
        "chosen_on_check": evaluate(check, chosen_thresholds),
        "current_on_check": evaluate(check, CURRENT),
        "chosen_by_source_on_check": {
            source: evaluate([c for c in check if c["source"] == source], chosen_thresholds)
            for source in sorted({c["source"] for c in check})},
        "current_by_source_on_check": {
            source: evaluate([c for c in check if c["source"] == source], CURRENT)
            for source in sorted({c["source"] for c in check})},
        "vote_ranking": vote_ranking(cases),
        "grid": sorted(points, key=_key),
        "cases": [{k: v for k, v in c.items() if k != "claim"} for c in cases],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = {k: report[k] for k in ("counts", "chosen", "current_on_calibration", "chosen_on_check",
                                      "current_on_check", "chosen_by_source_on_check",
                                      "current_by_source_on_check")}
    summary["top10"] = report["grid"][:10]
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
