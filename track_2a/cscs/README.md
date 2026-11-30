# Embedding-Training auf CSCS

Ein Job trainiert ein Embedding-Modell auf den OST-Tripeln und misst Basismodell und trainiertes Modell mit dem
Benchmark der Vorlagensuche (DE/FR/IT, OST-Testdaten und Holdout, die das Training nie sieht).

## Vorbereitung (lokal)

1. Trainingsdaten bauen (braucht die e5-Indizes, siehe `scripts/benchmark_vote_search.py`):
   `../.venv312/bin/python scripts/build_embedding_trainset.py`
2. Repo auf CSCS kopieren, inklusive der git-ignorierten Daten:
   `rsync -av --exclude .venv* --exclude .rag-index ./ <login>:<pfad>/track_2a/`
   Nötig sind `data/embedding_train/`, `data/hf/train.parquet`, `data/booklets/` und `data/booklet_catalog.json`.

## In `cscs/train_embedding.sbatch` eintragen

- `--account`: euer CSCS-Projekt
- `--partition`: die GPU-Partition (z. B. `normal`)
- `--environment`: eine EDF-Datei mit einem PyTorch-Container (Python 3.12, CUDA)

## Starten

    cd <pfad>/track_2a
    sbatch cscs/train_embedding.sbatch                                   # bge-m3
    BASE=intfloat/multilingual-e5-base sbatch cscs/train_embedding.sbatch

Ergebnisse: `runs/<name>/training_report.json`, das Modell in `runs/<name>/final`, die Benchmarks in
`results/genai/vote_search_benchmark/`. Diese drei zurückkopieren.

## Hochladen auf Hugging Face

Erst nach dem Benchmark und nur wenn das trainierte Modell besser ist:

    HF_TOKEN=... .venv-cscs/bin/python -c "from sentence_transformers import SentenceTransformer as S; \
      print(S('runs/<name>/final').push_to_hub('<org>/<name>', private=True))"
