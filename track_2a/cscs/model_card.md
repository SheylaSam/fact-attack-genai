---
license: mit
base_model: BAAI/bge-m3
datasets:
- OSTswiss/MNLIoverSwissVotingBooklets
language:
- de
- fr
- it
library_name: sentence-transformers
pipeline_tag: sentence-similarity
tags:
- sentence-transformers
- retrieval
- swiss-voting-booklets
- fact-checking
---

# fact-attack-bge-m3-ost

A multilingual embedding model for finding the right vote and passage in the official Swiss voting booklets
(*Abstimmungsbüchlein*, *explications du Conseil fédéral*, *spiegazioni del Consiglio federale*) for a political
claim in German, French or Italian.

It is [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) fine-tuned on claim–passage pairs from the
[OST dataset](https://huggingface.co/datasets/OSTswiss/MNLIoverSwissVotingBooklets). It powers the source search of
the *Fact Attack* claim-checking agent (FHNW module «Generative KI und Agentensysteme», HS 2026), which then lets
Apertus decide whether the booklet supports or contradicts the claim.

## Usage

The model was trained with the E5-style prefixes the agent uses: `query: ` for claims, `passage: ` for booklet text.

```python
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("JJukic22/fact-attack-bge-m3-ost")
claims = ["query: Selon le projet, le locataire devra obtenir le consentement écrit du bailleur pour sous-louer."]
passages = ["passage: Künftig müssen Mieterinnen und Mieter für eine Untermiete die schriftliche Zustimmung ..."]
scores = model.encode(claims, normalize_embeddings=True) @ model.encode(passages, normalize_embeddings=True).T
```

## Training data

- Source: OST dataset (1,488 claims on 20 voting dates), only claims labelled *entailment* or *contradiction*;
  neutral claims often concern content the booklet does not contain.
- Split by voting date: training on 13 dates (2020–2025), validation on 2 dates (March and June 2026). The OST test
  dates and the held-out vote of 27 September 2026 were never used.
- Each claim gives three triplets, one per booklet language: the claim, the booklet chunk of the correct vote that
  covers the gold reference (in German, French and Italian; the booklets list their votes in the same order on the
  same pages), and the most similar chunk of another vote as hard negative. Claims whose reference text other votes
  print as well (boilerplate) were removed.
- 1,518 training and 306 validation triplets (506 and 102 claims).

## Training

MultipleNegativesRankingLoss (cached, batch size 128) with in-batch and hard negatives, 3 epochs, learning rate 2e-5,
max sequence length 512, one GPU on CSCS Clariden (about two minutes). Validation triplet accuracy rose from 0.64 to
0.80.

## Evaluation

Share of claims whose correct vote is ranked first by the agent's vote search (index over German, French and Italian
booklets, supported and contradicted claims only). Two training runs (seeds 42 and 7) agree within two points; the
table shows seed 42, the published model.

| Claims | bge-m3 | this model |
|---|---|---|
| OST test dates, German (89) | 0.753 | 0.809 |
| OST test dates, French (75) | 0.600 | 0.653 |
| OST test dates, Italian (91) | 0.703 | 0.802 |
| Held-out vote 27.09.2026, German / French / Italian (20 each) | 0.85 / 0.55 / 0.70 | 0.85 / 0.55 / 0.75 |

## Limitations

- Trained and measured on claims in the OST style, which often name their source ("According to the summary …").
  Free-form claims by citizens are not yet measured.
- Small data: about 500 training claims. The held-out vote has only 20 claims per language; one claim is five points.
- It finds passages; it does not decide whether a claim is true. Predictions describe the relation between a claim
  and the official booklet and are not political advice.
