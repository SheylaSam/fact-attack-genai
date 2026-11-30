#!/bin/bash
# Fine-tune an embedding model on the OST triplets and benchmark base and trained model (vote search, DE/FR/IT).
# Before submitting: fill in the three <...> lines (see cscs/README.md), then from track_2a/:
#   sbatch cscs/train_embedding.sbatch                    # bge-m3
#   BASE=intfloat/multilingual-e5-base sbatch cscs/train_embedding.sbatch
#SBATCH --job-name=fa-embedding
#SBATCH --account=<PROJEKT>
#SBATCH --partition=<PARTITION>
#SBATCH --environment=<EDF-DATEI>
#SBATCH --nodes=1
#SBATCH --gpus-per-node=1
#SBATCH --time=03:00:00
#SBATCH --output=logs/%x-%j.out
set -euo pipefail

BASE="${BASE:-BAAI/bge-m3}"
NAME="${NAME:-$(echo "$BASE" | tr '/' '_')-ost}"
cd "$SLURM_SUBMIT_DIR"
mkdir -p logs runs

# Python environment on top of the container's torch
if [ ! -d .venv-cscs ]; then
  python -m venv --system-site-packages .venv-cscs
  .venv-cscs/bin/pip install --quiet -r requirements.txt -r requirements-rag.txt -r requirements-train.txt
fi
PY=.venv-cscs/bin/python
export RAG_DEVICE=cuda
export AGENT_INDEX_DIR="${AGENT_INDEX_DIR:-$PWD/runs/index}"

echo "== Training $BASE -> runs/$NAME"
$PY scripts/train_embedding.py --base "$BASE" --output "runs/$NAME" --cached --batch-size 128 --epochs 3

echo "== Benchmark Basismodell"
$PY scripts/benchmark_vote_search.py --encoder "$BASE"
echo "== Benchmark trainiertes Modell"
$PY scripts/benchmark_vote_search.py --encoder "runs/$NAME/final"
