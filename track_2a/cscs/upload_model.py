"""Upload a trained embedding model with its model card to a private Hugging Face repository.

Run on Clariden inside the training container (see cscs/README.md), with HF_TOKEN set to a write token:
  srun -A g234 -p normal --environment=fact-attack --time=00:15:00 \
      .venv-cscs/bin/python cscs/upload_model.py
"""
import argparse
import os
from pathlib import Path
import shutil
import sys

DEFAULT_MODEL = "runs/BAAI_bge-m3-ost/final"
DEFAULT_REPO = "JJukic22/fact-attack-bge-m3-ost"
CARD = Path(__file__).resolve().parent / "model_card.md"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", type=Path, default=Path(DEFAULT_MODEL))
    parser.add_argument("--repo", default=DEFAULT_REPO)
    args = parser.parse_args()
    if not os.environ.get("HF_TOKEN"):
        print("HF_TOKEN fehlt: zuerst 'read -s HF_TOKEN && export HF_TOKEN' ausführen.", file=sys.stderr)
        return 1
    if not (args.model / "config.json").is_file():
        print(f"Kein Modell in {args.model}.", file=sys.stderr)
        return 1
    shutil.copyfile(CARD, args.model / "README.md")  # the model card becomes the repository's README

    from huggingface_hub import HfApi
    api = HfApi()
    api.create_repo(args.repo, private=True, exist_ok=True)
    commit = api.upload_folder(folder_path=str(args.model), repo_id=args.repo,
                               commit_message="Fine-tuned bge-m3 for the Fact Attack vote search")
    print(f"Hochgeladen (privat): https://huggingface.co/{args.repo}")
    print(f"Commit: {commit}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
