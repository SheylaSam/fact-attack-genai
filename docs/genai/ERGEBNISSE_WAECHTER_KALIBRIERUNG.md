# Wächter: Kalibrierung auf mehr Daten

Stand 30.11.2026, Branch `genai/waechter-kalibrierung`. Nur lokaler Index und Encoder: keine Apertus-Anfrage, das gesperrte
Testset wurde nicht gelesen. `settings.py` ist **nicht** geändert; die Schwellen gehören zum Freeze der Stufe 5.

Skript: `track_2a/scripts/calibrate_guard_extended.py`, Report: `track_2a/results/genai/agent_guard_calibration_extended.json`.

## Daten

| Quelle | Inhalt | Teil |
|---|---|---|
| `dev` | Dev-Teil des Testsets: 34 Fälle mit Vorlage, 2 mehrdeutig, 1 ohne Abstimmung | Kalibrierung |
| `ost` | OST-Datensatz, Referenz aus einem DE-Büchlein, Vorlage über den Titel: 451 Behauptungen (158 DE) | Daten der OST-Dev-Daten → Kalibrierung, OST-Testdaten → Kontrolle |
| `holdout` | Holdout 27.09.2026: 90 Behauptungen (30 DE) | Kontrolle |
| `gk` | `data/genai/guard_calibration/cases.jsonl`: 12 mehrdeutig, 16 ohne Abstimmung, von Claude entworfen; Prüfstand siehe «Abschluss» | ungerade Nummer → Kalibrierung, gerade → Kontrolle |

Für die Schwellen zählen nur deutsche Behauptungen. Für 2022-09-25 fehlt im Index die Vorlage «Zusatzfinanzierung der AHV
durch eine Erhöhung der Mehrwertsteuer» (4 OST-Zeilen nicht zugeordnet); vermutlich wird sie im Büchlein mit AHV 21 als
ein Teil gelesen.

## Befund 1: Die Vorlagensuche ist ausserhalb des Testset-Stils schwach

Anteil der Behauptungen mit der richtigen Vorlage auf Rang 1:

| Satz | e5-small (heute) | bge-m3 |
|---|---|---|
| Dev, DE, frei formuliert (34) | 0.88 | **0.97** |
| Holdout DE / FR / IT (je 30) | 0.60 / **0.00** / 0.20 | 0.67 / **0.43** / 0.57 |
| OST DE / FR / IT (158 / 148 / 145) | 0.54 / 0.26 / 0.43 | 0.54 / 0.43 / 0.47 |

- Französische und italienische Behauptungen finden mit e5-small die Vorlage kaum (Holdout FR: 0 von 30).
- Formelhafte Behauptungen («Laut der Zusammenfassung …», «Der Bundesrat vertritt …») sind für beide Modelle schwer.
- bge-m3 ist bei frei formulierten DE-Behauptungen und bei FR/IT klar besser, aber 5× grösser (568 M Parameter).

## Befund 2: Eine Schwelle allein senkt die Rückfragen nicht

Mit beiden Encodern tauschen die Schwellen unnötige Rückfragen gegen falsche Sicherheit; die Scores der richtigen und der
nächsten Vorlage liegen zu nah beieinander. Gewichtung der Auswahl: 3 × (verpasste Mehrdeutigkeit, falsches «keine»,
falsche Sicherheit), 1 × (unnötige Rückfrage, verpasstes «keine»).

Kontrollteil (64 DE-Fälle mit Vorlage, 5 mehrdeutig, 8 ohne Abstimmung):

| Encoder / Schwelle | verpasst mehrdeutig | falsche Sicherheit | unnötige Rückfragen | verpasst «keine» |
|---|---|---|---|---|
| e5, heute 0.01 / 0.0 / – | 1 | 10 | 11 | 8 |
| e5, gewählt 0.0175 / 0.25 / – | 0 | 3 | 17 | 8 |
| e5, Kompromiss 0.02 / 0.6 / – (über alle DE-Fälle) | 0 von 14 | 16 von 222 | 26 von 222 | 17 von 17 |
| bge-m3, gewählt 0.08 / 0.0 / 0.55 | 0 | 0 | 21 | 7 |

- Das **Trefferverhältnis** trennt besser als der Score-Abstand: Bei echt mehrdeutigen Fällen hat die zweite Vorlage meist
  ≥ 60 % der Treffer, bei eindeutigen im Median 38 %. Die heutige Einstellung 0.0 schaltet das Kriterium ab.
- **«keine»** lässt sich mit keinem der beiden Encoder über den Top-Score trennen (e5: ohne Abstimmung 0.85–0.88, mit
  Vorlage 0.87–0.91).

## Empfehlung

1. **Kurzfristig, falls das Team die Schwelle ändern will:** e5 mit 0.02 / 0.6. Verpasst keinen der 14 mehrdeutigen Fälle
   (heute 4), etwas weniger falsche Sicherheit, ähnlich viele Rückfragen. Braucht einen neuen Freeze und eine Messung auf
   einem neuen Testset.
2. **Der grössere Hebel ist nicht die Schwelle, sondern die Entscheidung:** Statt einer festen Schwelle könnte ein
   Reranker (Cross-Encoder) über die Top-5-Vorlagen oder eine Apertus-Anfrage mit Titeln und besten Sätzen der Kandidaten
   entscheiden, ob die Behauptung eine Vorlage erkennen lässt. Das betrifft auch «keine».
3. **FR/IT:** bge-m3 (oder ein auf dem OST-Datensatz feinjustiertes Modell) bzw. Übersetzung der Behauptung vor der Suche
   (`query_translation.py`, kostet eine Apertus-Anfrage).

## Abschluss (30.11.2026)

- **Prüfung der `gk`-Fälle** mit dem Prüfblatt (Artifact, neutrale Nummern, `review_map.json`), Antworten in
  `data/genai/guard_calibration/label_review.jsonl`. Prüfer: Josip, **nicht blind** (die Datei mit den Labels war vorher offen).
  - Ohne Abstimmung: 16 von 16 übereinstimmend (3 als unsicher markiert). In `cases.jsonl` als bestätigt vermerkt.
  - Mehrdeutig: 1 von 13 übereinstimmend. Josip wählte meist die beste statt jede passende Vorlage; das ist eine andere
    Definition als die des Wächters. Die 11 übrigen Fälle tragen das Label von Claude mit `review: offen`.
  - `gk-m08` (AHV über Mehrwertsteuer) ist gestrichen: Die Vorlage von 2022 fehlt im Index, gegen den Index ist der Fall
    eindeutig.
- **Entscheid:** Schwellen in `settings.py` bleiben unverändert (0.01 / 0.0 / None). Falls sie später geändert werden:
  0.02 / 0.6, nach blinder Zweitprüfung der offenen Fälle und mit neuem Freeze.
- **Weiter** mit der Vorlagensuche für Französisch und Italienisch (Befund 1).
