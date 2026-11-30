"""Training triplets (claim, booklet passage that supports or contradicts it, hard negative) for fine-tuning the
agent's embedding model on the OST dataset.

No Apertus, no LLM. Built from the persisted e5-small agent indexes in German, French and Italian (build them first,
e.g. with scripts/benchmark_vote_search.py): their chunks are the passages the agent searches.

Which claims:
  - OST claims with label 0 (entailment) or 2 (contradiction); neutral claims often name content the booklet lacks
  - only OST dev dates (hf_dataset.split_dates): the OST test dates stay for the benchmark
  - never the holdout date 2026-09-27 and never the agent testset (it is not read at all)

Passages (a vote is the same across languages: same order, same pages; see benchmark_vote_search.py):
  - positive in the reference's language: the chunk of the gold vote that covers most words of the reference string
    (at least MIN_COVER of them, otherwise the claim is skipped)
  - positives in the two other languages: the chunk on the same page of the gold vote most similar to that positive
    (cosine of the stored e5 passage vectors; parallel booklet text)
  - claims whose reference another vote's chunk covers just as well (at least MIN_COVER) are skipped as generic:
    boilerplate such as "the Federal Assembly recommends rejecting the initiative" belongs to no single vote
  - hard negatives per language: the chunks of other votes closest to the claim (e5 query vector), none of which also
    belongs to the gold vote

Split: validation = the two latest OST dev dates, train = the other dev dates.

Output (git-ignored, reproducible): data/embedding_train/{train,validation}.jsonl, one triplet per claim and passage
language, plus manifest.json with counts, dates and file hashes.

Usage (from track_2a/):
  ../.venv312/bin/python scripts/build_embedding_trainset.py
"""
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Dict, List

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from benchmark_vote_search import LANGUAGES, vote_key  # noqa: E402
from src import config, hf_dataset  # noqa: E402
from src.agent import settings  # noqa: E402
from src.agent.source_index import COLLECTION, SourceIndex  # noqa: E402
from src.booklet_catalog import load_catalog  # noqa: E402
from src.vector_rag import E5Encoder  # noqa: E402

OUT_DIR = config.DATA_DIR / "embedding_train"
HOLDOUT_DATE = "2026-09-27"
MIN_COVER = 0.5
NEGATIVES = 3
VALIDATION_DATES = 2


def _words(text: str) -> set:
    return set(re.findall(r"\w{3,}", text.lower()))


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def load_chunks(index: SourceIndex) -> List[dict]:
    """Every distinct chunk text of one index with its page, vote keys and stored vector."""
    chunks: Dict[str, dict] = {}
    offset = None
    while True:
        points, offset = index.client.scroll(COLLECTION, limit=512, offset=offset, with_payload=True,
                                             with_vectors=True)
        for point in points:
            p = point.payload
            entry = chunks.setdefault(p["text"], {"text": p["text"], "page": int(p["page_number"]), "keys": set(),
                                                  "vector": np.asarray(point.vector, dtype=np.float32)})
            entry["keys"].add(vote_key(p["vote_id"]))
        if offset is None:
            break
    return list(chunks.values())


def main() -> int:
    catalog = load_catalog(config.DATA_DIR / "booklet_catalog.json")
    encoder = E5Encoder()
    indexes = {lang: SourceIndex(catalog, config.BOOKLETS_DIR, encoder=encoder, index_dir=settings.INDEX_DIR,
                                 languages=(lang,)) for lang in LANGUAGES}
    try:
        titles = {(v.date, lang, _norm(v.title)): vote_key(v.vote_id)
                  for lang, index in indexes.items() for v in index.votes.values()}
        chunks = {lang: load_chunks(index) for lang, index in indexes.items()}
    finally:
        for index in indexes.values():
            index.close()
    matrix = {lang: np.stack([c["vector"] for c in chunks[lang]]) for lang in LANGUAGES}

    rows = hf_dataset.load_rows()
    test_dates = set(hf_dataset.split_dates([r["booklet_publish_date"] for r in rows]))
    dev_dates = sorted({r["booklet_publish_date"] for r in rows} - test_dates - {HOLDOUT_DATE})
    validation_dates = set(dev_dates[-VALIDATION_DATES:])
    claims = [r for r in rows if r["entailment_label"] in (0, 2) and r["booklet_publish_date"] in dev_dates]
    query_vectors = np.asarray(encoder.encode([r["claim"][:1000] for r in claims], query=True), dtype=np.float32)

    out = {"train": [], "validation": []}
    skipped = {"no_vote": 0, "no_positive": 0, "generic": 0}
    for row, qv in zip(claims, query_vectors):
        key = titles.get((row["booklet_publish_date"], row["reference_language"], _norm(row["vote"])))
        if key is None:
            skipped["no_vote"] += 1
            continue
        ref_words = _words(row["reference_string"])
        own = [c for c in chunks[row["reference_language"]] if key in c["keys"]]
        best = max(own, key=lambda c: len(ref_words & _words(c["text"])), default=None)
        if best is None or not ref_words or len(ref_words & _words(best["text"])) / len(ref_words) < MIN_COVER:
            skipped["no_positive"] += 1
            continue
        if any(key not in c["keys"] and len(ref_words & _words(c["text"])) / len(ref_words) >= MIN_COVER
               for c in chunks[row["reference_language"]]):  # boilerplate that other votes print as well
            skipped["generic"] += 1
            continue
        split = "validation" if row["booklet_publish_date"] in validation_dates else "train"
        for lang in LANGUAGES:
            if lang == row["reference_language"]:
                positive = best
            else:  # the parallel chunk: same vote, same page, closest stored vector
                same_page = [c for c in chunks[lang] if key in c["keys"] and c["page"] == best["page"]]
                if not same_page:
                    continue
                positive = max(same_page, key=lambda c: float(c["vector"] @ best["vector"]))
            scores = matrix[lang] @ qv
            negatives = []
            for i in np.argsort(-scores):
                chunk = chunks[lang][int(i)]
                if key not in chunk["keys"]:
                    negatives.append(chunk["text"])
                if len(negatives) == NEGATIVES:
                    break
            out[split].append({"anchor": row["claim"], "positive": positive["text"], "negative": negatives[0],
                               "negatives": negatives,
                               "meta": {"id": row["id"], "date": row["booklet_publish_date"], "vote": key,
                                        "claim_language": row["claim_language"], "passage_language": lang,
                                        "page": positive["page"], "label": row["entailment_label"]}})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"source": "OSTswiss/MNLIoverSwissVotingBooklets", "labels": [0, 2], "min_cover": MIN_COVER,
                "train_dates": sorted(set(dev_dates) - validation_dates), "validation_dates": sorted(validation_dates),
                "excluded_dates": {"ost_test": sorted(test_dates), "holdout": HOLDOUT_DATE},
                "encoder_for_mining": encoder.identity, "skipped": skipped, "files": {}}
    for split, items in out.items():
        path = OUT_DIR / f"{split}.jsonl"
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")
        manifest["files"][path.name] = {"rows": len(items), "claims": len({i["meta"]["id"] for i in items}),
                                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False, default=str) + "\n",
                                           encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("train_dates", "validation_dates", "skipped", "files")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
