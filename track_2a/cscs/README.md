# Embedding-Training auf CSCS (Clariden, Projekt g234)

Ein Job trainiert ein Embedding-Modell auf den OST-Tripeln und misst Basismodell und trainiertes Modell mit dem
Benchmark der Vorlagensuche (DE/FR/IT, OST-Testdaten und Holdout, die das Training nie sieht).

## 1. Lokal: Trainingsdaten bauen (einmal)

    cd track_2a
    ../.venv312/bin/python scripts/build_embedding_trainset.py

## 2. Repo auf Clariden kopieren (auf Scratch, nicht ins Home)

    rsync -av --exclude '.venv*' --exclude .rag-index --exclude runs ./ clariden:/iopsstor/scratch/cscs/jjukic/fact-attack/track_2a/

Mitkommen müssen die git-ignorierten Daten `data/embedding_train/` und `data/hf/train.parquet`, dazu `data/booklets/`
und `data/booklet_catalog.json`. Der Befehl oben kopiert alles ausser Umgebungen und Indizes.

## 3. Auf Clariden einrichten (einmal)

    ssh -A clariden
    scontrol show partitions                 # GPU-Partition prüfen; die Jobdatei nimmt "normal"
    mkdir -p ~/.edf
    cp /iopsstor/scratch/cscs/jjukic/fact-attack/track_2a/cscs/fact-attack.toml ~/.edf/

## 4. Job starten

    cd /iopsstor/scratch/cscs/jjukic/fact-attack/track_2a
    sbatch cscs/train_embedding.sbatch                                     # bge-m3
    squeue -u jjukic                                                       # Status
    tail -f logs/fa-embedding-<jobid>.out                                  # Log

Ein zweites Modell zum Vergleich: `BASE=intfloat/multilingual-e5-base sbatch cscs/train_embedding.sbatch`

## 5. Ergebnisse zurückholen

    rsync -av clariden:/iopsstor/scratch/cscs/jjukic/fact-attack/track_2a/results/genai/vote_search_benchmark/ results/genai/vote_search_benchmark/
    rsync -av --include '*/' --include 'training_report.json' --exclude '*' \
      clariden:/iopsstor/scratch/cscs/jjukic/fact-attack/track_2a/runs/ runs/

Das trainierte Modell bleibt in `runs/<name>/final` auf Clariden.

## 6. Hochladen auf Hugging Face (erst nach dem Benchmark, nur wenn besser)

    HF_TOKEN=... .venv-cscs/bin/python -c "from sentence_transformers import SentenceTransformer as S; \
      print(S('runs/<name>/final').push_to_hub('<org>/<name>', private=True))"

## Wenn etwas scheitert

- `--environment` nicht gefunden: liegt `~/.edf/fact-attack.toml`?
- Image-Tag existiert nicht: in `fact-attack.toml` einen aktuellen Tag von `nvcr.io/nvidia/pytorch` eintragen.
- `pip install` scheitert an torch: Das Image bringt torch mit; die Umgebung nutzt es (`--system-site-packages`).
  Schick mir die letzten 30 Zeilen des Logs.
