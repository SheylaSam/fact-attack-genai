#!/bin/bash
# Fine-tune an embedding model on the OST triplets and benchmark base and trained model (vote search, DE/FR/IT).
# Cluster Clariden, project g234. Needs ~/.edf/fact-attack.toml (cscs/fact-attack.toml). From track_2a/ on scratch:
#   sbatch cscs/train_embedding.sbatch                    # bge-m3
#   BASE=intfloat/multilingual-e5-base sbatch cscs/train_embedding.sbatch
#SBATCH --job-name=fa-embedding
#SBATCH --account=g234
#SBATCH --partition=normal
#SBATCH --environment=fact-attack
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
fi
# idempotent: installs what is missing, so an existing environment gets new packages too
.venv-cscs/bin/pip install --quiet -c cscs/constraints.txt -r requirements-cscs.txt
PY=.venv-cscs/bin/python
export RAG_DEVICE=cuda
export HF_HOME="${HF_HOME:-$SCRATCH/hf-cache}"
export AGENT_INDEX_DIR="${AGENT_INDEX_DIR:-$PWD/runs/index}"

if [ "${SKIP_TRAIN:-0}" != "1" ]; then
  echo "== Training $BASE -> runs/$NAME"
  $PY scripts/train_embedding.py --base "$BASE" --output "runs/$NAME" --cached --batch-size 128 --epochs 3 --seed "${SEED:-42}"
fi

if [ "${SKIP_BASE:-0}" != "1" ]; then
  echo "== Benchmark Basismodell"
  $PY scripts/benchmark_vote_search.py --encoder "$BASE"
fi
echo "== Benchmark trainiertes Modell"
$PY scripts/benchmark_vote_search.py --encoder "runs/$NAME/final"
