"""Fine-tune a multilingual embedding model for the agent's vote and passage search on the OST triplets.

Input: data/embedding_train/{train,validation}.jsonl from scripts/build_embedding_trainset.py (anchor = claim,
positive = booklet chunk of the gold vote, negative = closest chunk of another vote). The agent's encoder
(src/vector_rag.E5Encoder) prefixes every text with "query: " or "passage: ", so training does the same.

Loss: MultipleNegativesRankingLoss (in-batch negatives plus the hard negative); with --cached the cached variant, which
allows large batches on one GPU. The NO_DUPLICATES batch sampler keeps the three language copies of one claim apart, so
a claim's own passage in another language is never an in-batch negative.

The validation triplets are scored before and after training (TripletEvaluator: share of triplets where the positive is
closer than the negative). The real measure is scripts/benchmark_vote_search.py with the trained model on the OST test
dates and the holdout, which training never sees.

Usage:
  python scripts/train_embedding.py --base intfloat/multilingual-e5-small --output runs/e5-small-ost --epochs 1 --limit 64
  python scripts/train_embedding.py --base BAAI/bge-m3 --output runs/bge-m3-ost --cached --batch-size 128
  ... --push-to-hub <org>/<name>   (private repository; needs HF_TOKEN)
"""
import argparse
import json
from pathlib import Path
import sys
import time
from typing import Optional, Sequence

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "embedding_train"
QUERY, PASSAGE = "query: ", "passage: "


def load_split(path: Path, limit: Optional[int] = None):
    from datasets import Dataset
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit:
        rows = rows[:limit]
    return Dataset.from_dict({"anchor": [QUERY + r["anchor"] for r in rows],
                              "positive": [PASSAGE + r["positive"] for r in rows],
                              "negative": [PASSAGE + r["negative"] for r in rows]})


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", required=True, help="Basismodell auf Hugging Face, z. B. BAAI/bge-m3")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=DATA_DIR)
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--max-seq-length", type=int, default=512)
    parser.add_argument("--cached", action="store_true", help="CachedMultipleNegativesRankingLoss")
    parser.add_argument("--mini-batch-size", type=int, default=16)
    parser.add_argument("--limit", type=int, help="nur die ersten N Tripel (Rauchtest)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cpu", action="store_true", help="auf der CPU trainieren (Rauchtest)")
    parser.add_argument("--push-to-hub", help="privates HF-Repo <org>/<name>")
    args = parser.parse_args(argv)

    import torch
    from sentence_transformers import SentenceTransformer, losses
    from sentence_transformers.evaluation import TripletEvaluator
    from sentence_transformers.trainer import SentenceTransformerTrainer
    from sentence_transformers.training_args import BatchSamplers, SentenceTransformerTrainingArguments

    train = load_split(args.data / "train.jsonl", args.limit)
    validation = load_split(args.data / "validation.jsonl", args.limit)
    model = SentenceTransformer(args.base, device="cpu" if args.cpu else None)
    model.max_seq_length = min(args.max_seq_length, model.max_seq_length or args.max_seq_length)

    evaluator = TripletEvaluator(anchors=validation["anchor"], positives=validation["positive"],
                                 negatives=validation["negative"], name="validation")
    before = evaluator(model)
    print("vor dem Training:", json.dumps(before), flush=True)

    loss = (losses.CachedMultipleNegativesRankingLoss(model, mini_batch_size=args.mini_batch_size) if args.cached
            else losses.MultipleNegativesRankingLoss(model))
    cuda = torch.cuda.is_available()
    training_args = SentenceTransformerTrainingArguments(
        output_dir=str(args.output / "checkpoints"), num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size, per_device_eval_batch_size=args.batch_size,
        learning_rate=args.lr, warmup_ratio=0.1, seed=args.seed,
        bf16=cuda and torch.cuda.is_bf16_supported(), batch_sampler=BatchSamplers.NO_DUPLICATES,
        eval_strategy="epoch", save_strategy="epoch", save_total_limit=1, logging_steps=10, report_to="none",
        use_cpu=args.cpu)
    started = time.time()
    trainer = SentenceTransformerTrainer(model=model, args=training_args, train_dataset=train,
                                         eval_dataset=validation, loss=loss, evaluator=evaluator)
    trainer.train()
    after = evaluator(model)
    print("nach dem Training:", json.dumps(after), flush=True)

    final = args.output / "final"
    model.save(str(final))
    report = {"base": args.base, "train_rows": len(train), "validation_rows": len(validation),
              "epochs": args.epochs, "batch_size": args.batch_size, "lr": args.lr, "cached": args.cached,
              "max_seq_length": model.max_seq_length, "seconds": round(time.time() - started),
              "validation_before": before, "validation_after": after,
              "data_manifest": json.loads((args.data / "manifest.json").read_text(encoding="utf-8"))
              if (args.data / "manifest.json").is_file() else None}
    (args.output / "training_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str)
                                                      + "\n", encoding="utf-8")
    print(f"Modell: {final}")
    if args.push_to_hub:
        url = model.push_to_hub(args.push_to_hub, private=True, exist_ok=True)
        print(f"Hochgeladen (privat): {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
