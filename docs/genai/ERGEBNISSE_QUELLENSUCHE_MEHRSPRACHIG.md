# Mehrsprachige Quellensuche und trainiertes Embedding-Modell

Stand 30.11.2026, Branch `genai/mehrsprachige-quellensuche`. Gemessen wurde nur die **Vorlagensuche** (Stufe 1 des
Agenten: Welche Vorlage gehört zur Behauptung?), offline und ohne Apertus. Das **Urteil** (gestützt, widersprochen,
nicht belegt) ist nicht gemessen. Das gesperrte Testset wurde nicht gelesen.

## Kurzfassung

- **FR/IT freigeschaltet.** Vorher endete jede französische oder italienische Behauptung ohne gewählte Quelle sofort
  mit «Quelle fehlt». Jetzt wird die Sprache vor der Prüfung festgelegt (in der Oberfläche automatisch erkannt,
  änderbar), und der Agent sucht in den Büchlein dieser Sprache.
- **Suche in der Sprache der Behauptung hilft stark.** Mit BM25 steigt FR auf dem Holdout von 0.25 auf 0.80
  (Vorlage auf Platz 1), IT von 0.10 auf 0.90.
- **Training verbessert das Embedding-Modell**, auf den OST-Testtagen um 5 bis 8 Punkte gegenüber bge-m3. Zwei
  Trainingsläufe (Seed 42 und 7) liegen höchstens 2 Punkte auseinander.
- **BM25 ist etwa gleich gut wie das trainierte Modell.** Auf den OST-Testtagen liegt das trainierte Modell vorne,
  auf dem kleinen Holdout BM25, unter den Top 5 sind beide fast gleich. Die Web-App bleibt deshalb vorerst bei BM25.
- Das trainierte Modell liegt privat auf Hugging Face: `JJukic22/fact-attack-bge-m3-ost`.

## Änderungen am Agenten

| Änderung | Ort |
|---|---|
| Sprachen der Quellensuche DE, FR, IT | `src/agent/settings.py` (`LANGUAGES`) |
| Sprache wird vor jeder Suche festgelegt, Suche nur in den Büchlein dieser Sprache | `src/agent/graph.py` (`prepare`), `src/agent/tools.py`, `src/agent/source_index.py`, `src/agent/lexical_index.py` |
| Dieselbe Vorlage in mehreren Sprachen zählt als ein Kandidat (sonst hielte der Wächter alles für mehrdeutig) | `source_index.merge_languages` |
| MCP: die Sprache setzt der Graph, nie das Modell | `src/agent/mcp_server.py`, `mcp_client.py` |
| Web-API: ohne Sprache wird sie aus dem Text erkannt statt still «de» | `src/web/api.py` |
| Oberfläche: Sprachauswahl vor dem Eingabefeld, automatische Erkennung beim Tippen, Wahl von Hand bleibt | `frontend/src/App.tsx`, `presentation.ts` |
| Sprachen ausserhalb DE/FR/IT enden weiterhin mit «Quelle fehlt» und dem Hinweis, die Quelle selbst zu wählen | `graph.LANGUAGE_REASON`, `agent_ui.TEXT_PICK_SOURCE` |

## Messaufbau

- **Skript:** `track_2a/scripts/benchmark_vote_search.py`, Ergebnisse in
  `track_2a/results/genai/vote_search_benchmark/`.
- **Vorlage über Sprachen hinweg:** Die Büchlein eines Abstimmungstags führen ihre Vorlagen in DE, FR und IT in
  derselben Reihenfolge auf denselben Seiten (geprüft für alle 22 Tage). Eine Vorlage heisst deshalb sprachunabhängig
  `Datum#k`.
- **Fälle mit bekannter Vorlage:**
  - OST-Datensatz, nur Behauptungen mit Label gestützt oder widersprochen; berichtet werden die **OST-Testtage**
    (2021-06-13, 2021-09-26, 2022-09-25, 2024-06-09, 2024-09-22), die das Training nie sah.
  - **Holdout** 27.09.2026, je 20 Behauptungen in DE, FR, IT.
  - **Dev** des Agenten-Testsets, 30 frei formulierte deutsche Behauptungen.
  - Neutrale Behauptungen sind ausgenommen: Viele handeln von Inhalten, die im Büchlein fehlen, ihre Vorlage ist
    nicht über den Inhalt auffindbar (Trefferquote 0 bis 10 %).
- **Indexmodi:** `same` = nur Büchlein in der Sprache der Behauptung (so arbeitet der Agent jetzt), `all` = alle drei
  Sprachen zusammengeführt, `de` = nur deutsche Büchlein (wie der Vektorindex vorher).
- **Mass:** Anteil mit der richtigen Vorlage auf Platz 1, in Klammern unter den 5 Kandidaten, die der Agent sieht.

## Ergebnisse

### Modus `same` (Suche in der Sprache der Behauptung, wie die App)

| Verfahren | OST-Test DE (89) | OST-Test FR (75) | OST-Test IT (91) | Holdout DE (20) | Holdout FR (20) | Holdout IT (20) | Dev DE (30) |
|---|---|---|---|---|---|---|---|
| BM25 (Web-App) | 0.73 (0.88) | 0.61 (0.79) | 0.72 (0.88) | 0.90 (1.00) | 0.80 (0.90) | 0.90 (1.00) | 0.90 (1.00) |
| e5-small | 0.69 (0.85) | 0.52 (0.73) | 0.74 (0.82) | 0.75 (0.85) | 0.25 (0.40) | 0.50 (0.75) | 0.87 (0.97) |
| bge-m3 | 0.74 (0.86) | 0.59 (0.73) | 0.69 (0.86) | 0.85 (1.00) | 0.60 (0.80) | 0.70 (0.90) | 0.97 (0.97) |
| bge-m3 trainiert, Seed 42 | 0.80 (0.86) | 0.67 (0.79) | 0.77 (0.91) | 0.85 (0.90) | 0.55 (0.80) | 0.75 (0.95) | 0.97 (1.00) |
| bge-m3 trainiert, Seed 7 | 0.82 (0.86) | 0.65 (0.79) | 0.77 (0.90) | 0.85 (0.90) | 0.60 (0.80) | 0.75 (0.95) | 0.97 (1.00) |

### Modus `de` (nur deutsche Büchlein, zum Vergleich mit vorher)

| Verfahren | OST-Test FR | OST-Test IT | Holdout FR | Holdout IT |
|---|---|---|---|---|
| BM25 | 0.36 | 0.23 | 0.25 | 0.10 |
| e5-small | 0.29 | 0.48 | 0.00 | 0.25 |
| bge-m3 trainiert, Seed 42 | 0.67 | 0.78 | 0.65 | 0.75 |

Im Agenten selbst kam dieser Modus für FR/IT nie zum Zug: Ohne gewählte Quelle endeten FR/IT-Behauptungen vorher
sofort mit «Quelle fehlt».

### Modus `all`

Nicht besser als `same`; mit BM25 deutlich schlechter (Holdout FR 0.55, IT 0.60), mit den Embedding-Modellen etwa
gleich. Alle Zahlen stehen in den Ergebnisdateien.

## Training des Embedding-Modells

- **Daten:** `scripts/build_embedding_trainset.py`. OST-Behauptungen mit Label gestützt oder widersprochen, nur
  OST-Dev-Tage: Training 13 Tage (2020 bis 2025), Validierung 2 Tage (2026-03-08, 2026-06-14). Ausgeschlossen: die
  5 OST-Testtage, der Holdout-Tag und das Agenten-Testset.
- **Tripel:** Behauptung, Abschnitt der richtigen Vorlage mit der Gold-Stelle (in DE, FR und IT, also drei Tripel je
  Behauptung), der ähnlichste Abschnitt einer anderen Vorlage als schwieriges Gegenbeispiel. Ausgelassen: 99
  Behauptungen ohne eindeutige Stelle, 19 generische (Textbausteine, die bei jeder Initiative stehen).
- **Umfang:** 1518 Trainings- und 306 Validierungstripel (506 und 102 Behauptungen).
- **Training:** `scripts/train_embedding.py` auf CSCS Clariden (`cscs/train_embedding.sbatch`), bge-m3,
  MultipleNegativesRankingLoss (gecacht, Batch 128), 3 Epochen, Lernrate 2e-5, etwa 2 Minuten auf einer GPU.
  Validierungsgenauigkeit der Tripel 0.64 → 0.80 (Seed 42) bzw. 0.81 (Seed 7).
- **Veröffentlicht:** privat als `JJukic22/fact-attack-bge-m3-ost` (Seed 42) mit Modellkarte `cscs/model_card.md`.

## Einordnung

- Der grösste Gewinn kommt aus der **Suche in der eigenen Sprache**, nicht aus dem Modell.
- **BM25 gegen trainiertes bge-m3:** Auf den OST-Testtagen (grösste Stichprobe) liegt das trainierte Modell 5 bis
  9 Punkte vorne, auf dem Holdout BM25 (FR 0.80 gegenüber 0.55, also 5 von 20 Fällen). Unter den Top 5 sind beide
  fast gleich. BM25 gewichtet Wörter aus dem Vorlagentitel, und OST-Behauptungen nennen die Vorlage oft beim Namen.
- **Die Web-App bleibt bei BM25:** kostenlos, lokal, schnell und etwa gleich gut. Für das trainierte Modell bräuchte
  die App einen entfernten Embedding-Dienst, weil das Modell nicht auf dem Mac laufen soll.
- **Eine frühere Tabelle im Chat** enthielt Zeilen über alle OST-Behauptungen. Diese schliessen Behauptungen aus dem
  Training ein und überschätzen den Gewinn. Massgeblich sind nur OST-Testtage, Holdout und Dev.

## Wächter für BM25 (DE/FR/IT)

Skript `scripts/calibrate_guard_multilingual.py`, Ergebnis `results/genai/agent_guard_calibration_lexical.json`. Suche
wie in der App (Stichwortindex, Sprache der Behauptung), Vorlagen sprachunabhängig verglichen. Kontrollteil: 315
Behauptungen mit bekannter Vorlage (OST-Testtage und Holdout in DE/FR/IT), 5 mehrdeutige, 8 ohne Abstimmung (DE).

| Abstand / Trefferanteil | Urteil auf falscher Vorlage | Rückfragen | davon unnötig | Mehrdeutige verpasst |
|---|---|---|---|---|
| 0.25 / 0.4 (bisher) | 14 | 113 (36 %) | 30 | 2 von 5 |
| **0.3 / 0.2 (übernommen)** | **4** | 136 (43 %) | 43 | 1 von 5 |
| 0.3 / 0.0 | 2 | 140 (44 %) | 45 | 1 von 5 |

- Die Schwelle tauscht Rückfragen gegen falsche Sicherheit, wie beim Vektorindex. Das Team will, dass der Agent
  nachfragt, statt zu raten: Die Person kennt das aktuelle Büchlein. Deshalb 0.3 / 0.2; der Trefferanteil hält
  zufällige Nebenvorlagen meist aus den Optionen.
- Bei französischen Holdout-Behauptungen fragt der Agent in mehr als der Hälfte der Fälle zurück.
- «Keine Vorlage» lässt sich über den Score nicht erkennen: Die beste Vorlage hat bei BM25 immer 1.0.
- Zusätzliche Stoppwörter für FR/IT wurden getestet und verworfen: Trefferquote unverändert, beim Wächter
  insgesamt schlechter.
- Die 5 mehrdeutigen Fälle des Kontrollteils stammen aus dem eigenen Kalibrierungssatz und sind nur teilweise geprüft.

## Grenzen

- Nur die Vorlagensuche ist gemessen, nicht das Urteil. Die meisten Fehlurteile der Stufe 5 (Klasse G) lagen auf der
  richtigen Vorlage; daran ändert eine bessere Suche wenig.
- Fast nur Behauptungen im OST-Stil. Frei formuliert sind nur die 30 deutschen Dev-Fälle; für FR und IT fehlen
  frei formulierte Behauptungen.
- Holdout mit 20 Fällen je Sprache: ein Fall entspricht 5 Punkten.
- Die Wächter-Schwelle des Vektorindex (e5: 0.01) ist nur auf deutsche Behauptungen kalibriert, für bge-m3 gar nicht.
  Die Schwelle von BM25 ist für DE/FR/IT kalibriert (siehe oben).
- Die Web-App wurde von Hand mit französischen Behauptungen geprüft; ein Lauf mit Apertus über ein Testset fehlt.

## Nachvollziehen

    cd track_2a
    ../.venv312/bin/python scripts/benchmark_vote_search.py --lexical                  # BM25, auf dem Mac
    ../.venv312/bin/python scripts/benchmark_vote_search.py                            # e5-small, auf dem Mac
    ../.venv312/bin/python scripts/build_embedding_trainset.py                         # Trainingsdaten
    sbatch cscs/train_embedding.sbatch                                                 # auf Clariden, siehe cscs/README.md

## Nächste Schritte

1. Wortzerlegung von BM25 verbessern (Stemmer je Sprache, Zerlegung deutscher Komposita) und mit dem Benchmark
   messen.
2. Neues Testset mit echten, frei formulierten Behauptungen in DE/FR/IT.
3. Endlauf des Agenten mit Apertus: BM25 gegen trainiertes bge-m3, gemessen an den Urteilen (Macro-F1),
   Rückfragen und Anfragen.
