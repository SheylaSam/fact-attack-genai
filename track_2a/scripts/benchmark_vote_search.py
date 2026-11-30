"""Benchmark of the agent's vote search ("suche_vorlagen") across claim languages, encoders and index languages.

No Apertus, no LLM. The locked test split of the agent testset is never read.

A vote is identified across languages by its key `date#k`: the booklets of one voting date list their votes in the same
order on the same pages in German, French and Italian (checked for all 22 dates of the catalog on 30.11.2026).

Cases (gold vote key known):
  ost      all 1488 claims of the OST dataset; gold by date and vote title in the reference's language
  holdout  the 90 claims of the 27 September 2026 holdout; gold by proposal
  dev      the German dev split of the agent testset with a gold vote

Index modes:
  de       German booklets only (the agent today)
  same     the booklets in the claim's language
  all      German, French and Italian booklets; candidates merged by vote key (best score, hits summed)

Neutral claims (OST label 1) are reported apart: many are about content the booklet does not contain, so their vote
cannot be found by content. All other groups hold only supported or contradicted claims (and the dev split).

Metrics per source and claim language: share with the gold vote at rank 1 (top1) and among the 5 candidates (top5),
and the mean reciprocal rank (mrr, 0 when not among the candidates). OST claims are also reported by OST split
(`hf_dataset.split_dates`): fine-tuning may only use the dev dates.

Usage (from track_2a/):
  ../.venv312/bin/python scripts/benchmark_vote_search.py --encoder intfloat/multilingual-e5-small
  RAG_DEVICE=mps ../.venv312/bin/python scripts/benchmark_vote_search.py --encoder BAAI/bge-m3
"""
import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
import sys
import time
from typing import Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config, hf_dataset  # noqa: E402
from src.agent import settings  # noqa: E402
from src.agent.source_index import SourceIndex  # noqa: E402
from src.agent.testset import load_testset  # noqa: E402
from src.agent.tools import MAX_QUERY_CHARS, VOTE_CANDIDATES  # noqa: E402
from src.booklet_catalog import load_catalog  # noqa: E402

LANGUAGES = ("de", "fr", "it")
MODES = ("de", "same", "all")
HOLDOUT_PATH = config.DATA_DIR / "holdout_2026-09-27" / "claims.jsonl"
HOLDOUT_KEYS = {"NI": "2026-09-27#1", "EI": "2026-09-27#2"}
RESULTS_DIR = Path(__file__).resolve().parents[1] / "results" / "genai" / "vote_search_benchmark"
NEUTRAL = 1  # OST label of a claim the booklet neither supports nor contradicts
WIDE = 15  # candidates fetched per language before merging by key


def vote_key(vote_id: str) -> str:
    """'2024-11-24_fr#3' -> '2024-11-24#3'."""
    source, k = vote_id.split("#")
    return f"{source.rsplit('_', 1)[0]}#{k}"


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def load_cases(indexes: Dict[str, SourceIndex]) -> List[dict]:
    titles = {}  # (date, language, normalized title) -> key
    for language, index in indexes.items():
        for vote in index.votes.values():
            titles[(vote.date, language, _norm(vote.title))] = vote_key(vote.vote_id)
    cases: List[dict] = []
    rows = hf_dataset.load_rows()
    test_dates = set(hf_dataset.split_dates([r["booklet_publish_date"] for r in rows]))
    unmapped = 0
    for row in rows:
        key = titles.get((row["booklet_publish_date"], row["reference_language"], _norm(row["vote"])))
        if key is None:
            unmapped += 1
            continue
        cases.append({"source": "ost", "id": row["id"], "language": row["claim_language"], "gold": key,
                      "label": row["entailment_label"],
                      "ost_split": "test" if row["booklet_publish_date"] in test_dates else "dev",
                      "claim": row["claim"]})
    for row in map(json.loads, HOLDOUT_PATH.read_text(encoding="utf-8").splitlines()):
        cases.append({"source": "holdout", "id": f"holdout-{row['n']:03d}", "language": row["claim_language"],
                      "gold": HOLDOUT_KEYS[row["proposal"]], "label": row["label"], "claim": row["claim"]})
    for case in load_testset("dev"):  # never the test split
        if case.vote_id is None or case.kind is not None:
            continue
        cases.append({"source": "dev", "id": case.id, "language": "de", "gold": vote_key(case.vote_id),
                      "label": None, "claim": case.claim})
    print(f"{len(cases)} Fälle, {unmapped} OST-Zeilen ohne Vorlage im Index", flush=True)
    return cases


def ranked_keys(indexes: Dict[str, SourceIndex], languages: Sequence[str], claim: str) -> List[str]:
    """Vote keys in rank order: best chunk score over the given languages, hits summed as tie-breaker."""
    query = claim[:MAX_QUERY_CHARS].strip()
    best: Dict[str, list] = {}
    for language in languages:
        for candidate in indexes[language].search_votes(query, k=WIDE if len(languages) > 1 else VOTE_CANDIDATES):
            entry = best.setdefault(vote_key(candidate.vote.vote_id), [float("-inf"), 0])
            entry[0] = max(entry[0], candidate.score)
            entry[1] += candidate.hits
    order = sorted(best.items(), key=lambda item: (-item[1][0], -item[1][1]))
    return [key for key, _ in order[:VOTE_CANDIDATES]]


def summarize(cases: List[dict], mode: str) -> Dict[str, dict]:
    groups: Dict[str, List[dict]] = defaultdict(list)
    for case in cases:
        if case["label"] == NEUTRAL:  # often about content the booklet lacks: the vote is not findable by content
            groups[f"neutral/{case['language']}"].append(case)
            continue
        groups[f"{case['source']}/{case['language']}"].append(case)
        if case["source"] == "ost":
            groups[f"ost-{case['ost_split']}/{case['language']}"].append(case)
        groups[f"alle/{case['language']}"].append(case)
    out = {}
    for name, members in sorted(groups.items()):
        ranks = [c["ranked"][mode].index(c["gold"]) + 1 if c["gold"] in c["ranked"][mode] else None for c in members]
        out[name] = {"n": len(members),
                     "top1": round(sum(r == 1 for r in ranks) / len(ranks), 3),
                     "top5": round(sum(r is not None for r in ranks) / len(ranks), 3),
                     "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 3)}
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--encoder", default="intfloat/multilingual-e5-small")
    parser.add_argument("--lexical", action="store_true",
                        help="Stichwortindex (BM25) des Agenten statt eines Embedding-Modells")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    started = time.time()
    catalog = load_catalog(config.DATA_DIR / "booklet_catalog.json")
    indexes = {}
    if args.lexical:
        from src.agent.lexical_index import LexicalSourceIndex
        identity = {"index": "lexical (BM25)"}
    else:
        from src.vector_rag import E5Encoder
        encoder = E5Encoder(model_name=args.encoder)
        identity = dict(encoder.identity)
    for language in LANGUAGES:
        if args.lexical:
            indexes[language] = LexicalSourceIndex(catalog, config.BOOKLETS_DIR, languages=(language,))
        else:
            indexes[language] = SourceIndex(catalog, config.BOOKLETS_DIR, encoder=encoder,
                                            index_dir=settings.INDEX_DIR, languages=(language,))
        print(f"Index {language}: {len(indexes[language].votes)} Vorlagen, {round(time.time() - started)} s",
              flush=True)
    try:
        cases = load_cases(indexes)
        for case in cases:
            case["ranked"] = {"de": ranked_keys(indexes, ("de",), case["claim"]),
                              "same": ranked_keys(indexes, (case["language"],), case["claim"]),
                              "all": ranked_keys(indexes, LANGUAGES, case["claim"])}
    finally:
        for index in indexes.values():
            getattr(index, "close", lambda: None)()
    report = {"date": date.today().isoformat(), "encoder": identity,
              "seconds": round(time.time() - started),
              "summary": {mode: summarize(cases, mode) for mode in MODES},
              "cases": [{k: v for k, v in c.items() if k != "claim"} for c in cases]}
    slug = "lexical_bm25" if args.lexical else re.sub(r"[^A-Za-z0-9.-]+", "_", args.encoder)
    output = args.output or RESULTS_DIR / f"{slug}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for mode in MODES:
        print(f"\n== Index {mode} ==")
        for name, s in report["summary"][mode].items():
            if name.split("/")[0] in ("alle", "holdout", "dev", "ost-test", "neutral"):
                print(f"  {name:16} n={s['n']:4}  top1 {s['top1']:.3f}  top5 {s['top5']:.3f}  mrr {s['mrr']:.3f}")
    print(f"\nReport: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
