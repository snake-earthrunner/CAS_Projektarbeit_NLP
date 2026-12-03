# Zero-Shot-Klassifizierungsdienst – Leserkommentare automatisch einsortieren

*Projektarbeit NLP Operations, CAS AI Operations, FHNW, Dezember 2026*

## Ziel und Umfang

Die fiktive Online-Zeitung «30Sekunden» soll Leserkommentare automatisch grob einsortieren, zum Beispiel in Zustimmung, Beleidigung oder Sarkasmus. Dafür wurde Folgendes gebaut:

- **Classifier-Dienst** (FastAPI, Python): `POST /classify` gibt zu einem Kommentar Label und Score zurück. Das Modell `facebook/bart-large-mnli` arbeitet als **Zero-Shot-Klassifizierer**: Es wurde für die Labels nicht trainiert, sondern prüft, wie gut jedes Label zum Kommentar passt, und nennt das passendste. Die sechs Labels sind `factual criticism`, `agreement`, `insult`, `hate speech`, `sarcasm` und `spam or off-topic`. Sie wurden vorab mit Tests ausgewählt (Abschnitt «Labelwahl»).
- **Microbatching:** Eintreffende Kommentare werden bis zu einem Zeitfenster von 200 ms oder bis zu einer Batchgrösse von 8 gesammelt und in einem Modellaufruf berechnet statt einzeln. Das läuft in einem Prozess, ohne externe Warteschlange.
- **Metriken und Dashboard:** Der Dienst liefert unter `/metrics` Zahlen über seinen Betrieb. **Prometheus** (Programm, das Metriken regelmässig abholt und speichert) holt sie alle 5 Sekunden ab. **Grafana** (Programm, das gespeicherte Metriken als Diagramme zeigt) stellt sie in 11 Panels dar.
- **Docker Compose** startet Dienst, Prometheus und Grafana mit einem Befehl. **k6** (Programm, das viele gleichzeitige Nutzer simuliert) erzeugt die Last für den Test.

## Architektur

![Architektur: k6 schickt Kommentare an den classifier-service, Prometheus holt die Metriken ab, Grafana zeigt das Dashboard](docs/architektur.svg)

## Ordnerstruktur

```
./
├─ docker-compose.yml         startet Classifier, Prometheus und Grafana
├─ classifier/                app.py (Dienst), Dockerfile, requirements.txt
├─ prometheus/prometheus.yml  holt alle 5 Sekunden die Metriken ab
├─ grafana/
│  ├─ make_dashboard.py       erzeugt das Dashboard-JSON
│  ├─ dashboards/             classifier.json
│  └─ provisioning/           Datenquelle und Dashboard (werden automatisch geladen)
├─ loadgen/loadtest.js        k6-Skript für den Lasttest
├─ docs/architektur.svg       Bild für diese README
└─ screenshots/               Dashboard-Screenshot vom Lasttest
```

## Starten und Ausführen

Voraussetzung: Docker Desktop läuft.

1. **Starten.** Im Hauptordner:

   ```bash
   docker compose up --build
   ```

   Der erste Start dauert mehrere Minuten, weil Image und Modell gross sind (rund 11 GB, siehe «Limitationen und Kommentare»).

2. **Warten**, bis der `classifier-service` «Application startup complete» ausgibt. Vorher antwortet `/classify` nicht.

3. **Kommentar klassifizieren.** In einem zweiten Terminal:

   ```bash
   curl -s -X POST localhost:8080/classify -H "Content-Type: application/json" \
     -d '{"comment": "Great article, I fully agree."}'
   ```

   Antwort:

   ```json
   {"comment":"Great article, I fully agree.","label":"agreement","score":0.99}
   ```

4. **Metriken ansehen.** Die Ausgabe ist lang, der Filter zeigt fünf Zeilen:

   ```bash
   curl -sL http://localhost:8080/metrics | grep -E "^(comments_classified_total|batches_processed_total|microbatch_queue_size|batch_size_sum|batch_size_count) "
   ```

   Beispielausgabe (die Zahlen hängen von den bisherigen Anfragen ab):

   ```
   comments_classified_total 70.0
   batches_processed_total 23.0
   batch_size_count 23.0
   batch_size_sum 70.0
   microbatch_queue_size 0.0
   ```

   `-L` folgt der Weiterleitung von `/metrics` auf `/metrics/`.

5. **Prometheus prüfen.** http://localhost:9090/targets öffnen. Steht beim Dienst `UP`, holt Prometheus die Metriken ab.

6. **Dashboard öffnen.** http://localhost:3000, Anmeldung `admin` / `admin`, dann «Dashboards», «30Sekunden Classifier (automatisch)». Es zeigt 11 Panels.

7. **Beenden.** `Strg+C`, dann `docker compose down`. Das Modell bleibt im Volume `modell-cache`. `docker compose down -v` löscht es, der nächste Start lädt es neu.

| Dienst | Adresse |
|---|---|
| Classifier | http://localhost:8080 (`/docs`, `/metrics`) |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

Alle Dienste sind nur lokal erreichbar (`127.0.0.1`).

## Dashboard und Metriken

Der Dienst liefert zehn Metriken unter `/metrics`. Das Dashboard «30Sekunden Classifier (automatisch)» wird beim Start von selbst geladen und zeigt sie in 11 Panels. Jedes Panel hat ein Info-Symbol, das erklärt, was es misst.

| Metrik | Typ | Bedeutung | Panel im Dashboard |
|---|---|---|---|
| `comments_classified_total` | Counter | klassifizierte Kommentare | Kommentare pro Sekunde |
| `batches_processed_total` | Counter | erfolgreich verarbeitete Batches | Batches pro Minute |
| `batch_size` | Histogram | Kommentare pro Batch | Durchschnittliche Batch-Grösse |
| `batch_inference_duration_seconds` | Histogram | Rechenzeit pro Batch | p95 Inference-Latenz |
| `batch_wait_time_seconds` | Histogram | Wartezeit in der Warteschlange | p95 Batch-Wartezeit |
| `microbatch_queue_size` | Gauge | aktuell wartende Kommentare | Queue-Grösse |
| `comments_classified_by_label_total` | Counter, je `label` | Kommentare pro Label | Kommentare nach Label |
| `batch_trigger_total` | Counter, je `reason` | Auslöser: `window` (Zeitfenster) oder `max_size` (Batch voll) | Batches nach Auslöser |
| `classification_errors_total` | Counter | fehlgeschlagene Batches | Fehler pro Minute |
| `request_duration_seconds` | Histogram | Dauer von Eingang bis Antwort | p95 Gesamtdauer pro Anfrage |

*Ein Counter zählt nur aufwärts, ein Gauge zeigt den aktuellen Wert, ein Histogram sortiert Messwerte in Bereiche.* Ein zusätzliches Panel, «Virtuelle Nutzer (k6)», zeigt die Messwerte von k6 und ist nur während eines Lasttests gefüllt.

`grafana/dashboards/classifier.json` wird von `grafana/make_dashboard.py` erzeugt.

## Lasttest

Skript: `loadgen/loadtest.js` (k6), Dauer ca. 4 Minuten. Der `classifier-service` muss laufen. Im Hauptordner folgenden Befehl ausführen:

```bash
docker run --rm -i --network projektarbeit_nlp_default \
  -e K6_PROMETHEUS_RW_SERVER_URL=http://prometheus:9090/api/v1/write \
  grafana/k6:2.3.0 run -o experimental-prometheus-rw - < loadgen/loadtest.js
```

Der Netzname ist in `docker-compose.yml` festgelegt (`name:`) und hängt nicht vom Ordnernamen ab. k6 schickt seine Messwerte an Prometheus, damit das Dashboard die Nutzer zeigt.

**Lastprofil:** Jeder virtuelle Nutzer schickt einen Kommentar, wartet auf die Antwort und schickt dann sofort den nächsten.

| Phase | Dauer | Nutzer |
|---|---|---|
| Hochfahren | 30 s | 0 auf 8 |
| Dauerlast | 2 min | 8 auf 16 |
| Spitze | 1 min | 16 auf 40 |
| Abbau | 30 s | 40 auf 0 |

**Kommentare:** 12 englische Testkommentare, zwei je Label, reihum verteilt. Alle Testkommentare sind frei erfunden und dienen dazu, den Kommentar-Klassifizierungsdienst zu prüfen. Zwei Beispiele:

- «You are an idiot if you believe this nonsense.» (vorgesehenes Label: `insult`)
- «Buy cheap watches now at www.best-deals.example, click here!» (vorgesehenes Label: `spam or off-topic`)

**Prüfung:** Jede Antwort muss Status 200 und ein Label haben.

**Ergebnis aus drei Läufen:** 653, 644 und 643 Anfragen, je 0 Fehler, etwa 2,7 Kommentare pro Sekunde, mittlere Antwortzeit etwa 6 s, p95 der Gesamtdauer 13,4 / 14,9 / 14,7 s (p95: 95 von 100 Anfragen waren schneller). Der Dienst ist bei 2,7 bis 2,9 Kommentaren pro Sekunde ausgelastet. Weitere Nutzer verlängern nur die Wartezeit.

**Vergleich ohne Microbatching:** Derselbe Test mit `MAX_BATCH = 1`, also jeder Kommentar einzeln: 552 Anfragen, 2,26 Kommentare pro Sekunde, mittlere Antwortzeit 7,36 s, 0 Fehler. Mit Batch 8 waren es im Mittel 647 Anfragen (etwa 2,7 Kommentare pro Sekunde). In dieser Einzelmessung im Container lag der Durchsatz mit Batch 8 etwa 17 % höher. Der Vergleich beruht auf einem Lauf mit Batch 1, ausserhalb von Docker wurde er nicht gemessen.

**Screenshot:** `screenshots/dashboard-lasttest.png`, Dashboard nach Lauf 3, kurz nach Testende, Zeitraum «Last 10 minutes».

![Dashboard beim Lasttest](screenshots/dashboard-lasttest.png)

## Microbatching

Umgesetzt in `classifier/app.py`, in einem Prozess. Endpoint und Batcher teilen sich eine `asyncio.Queue`:

```
POST /classify ──► Warteschlange ──► Batcher (Hintergrundaufgabe) ──► Modell
      ▲                                       │
      └──────── Ergebnis über ein Future ◄────┘
```

1. **Annahme:** Der Endpoint legt Text, ein `Future` (Platzhalter für die Antwort) und die Eintreffzeit in die Warteschlange und wartet auf das `Future`. Andere Anfragen werden weiter angenommen.
2. **Sammeln:** Der erste Kommentar startet das Zeitfenster (`FENSTER`, 200 ms). Gesammelt wird, bis es abläuft oder der Batch voll ist (`MAX_BATCH`, 8). Was zuerst eintritt, zählt (`batch_trigger_total`). Unter wenig Last überwiegt das Zeitfenster, ab etwa 8 gleichzeitigen Nutzern waren die Batches im Lasttest im Schnitt voll (siehe Screenshot).
3. **Rechnen:** Ein Aufruf der Zero-Shot-Pipeline für alle Kommentare. Je Kommentar entstehen 6 Paare (Kommentar, Label), bei 8 Kommentaren also 48. Der Aufruf läuft in einem eigenen Thread (`asyncio.to_thread`), damit der Dienst weiter antwortet.
4. **Zurückgeben:** Jedes `Future` erhält sein Ergebnis. Bei einem Fehler erhalten alle Kommentare des Batches den Fehler, und `classification_errors_total` steigt.

Einstellungen (`FENSTER`, `MAX_BATCH`, Labels, Mustersatz) stehen oben in `app.py`. Bewusste Vereinfachungen: nur ein Uvicorn-Prozess (jeder Prozess hätte eine eigene Warteschlange), und die Warteschlange liegt im Arbeitsspeicher und geht bei einem Absturz verloren.

## Labelwahl

Die Labels wurden vor dem Bau des Dienstes mit dem Modell getestet, damit es möglichst oft das passende Label nennt. Dafür wurden Kommentare von Hand geschrieben, jeweils mit einem vorgesehenen Label. Das Modell klassifizierte sie, und gezählt wurde, wie oft es das vorgesehene Label nannte («X von N»). Raten ergäbe bei sechs Labels 17 %. Die Testskripte liegen nicht im Repo.

**Was verglichen wurde:**

- **Themen oder Tonlagen:** Ein Thema sagt, worum es geht (Politik, Wirtschaft, Wetter). Eine Tonlage sagt, wie sich der Kommentar äussert (Zustimmung, Beleidigung, Sarkasmus). Beides mit eindeutigen und mit schwereren Kommentaren.
- **Sprache:** Deutsch, Englisch und gemischt (deutsche Kommentare, englische Labels).
- **Mustersatz:** Der Satz, in den das Label eingesetzt wird, zum Beispiel «This comment is about {}.». Sechs Sätze wurden getestet.
- **`multi_label`:** Jedes Label wird einzeln bewertet (Score 0 bis 1) statt alle zusammen auf Summe 1.
- **Kontrolle:** 12 neue Kommentare, damit die Wahl nicht nur an den Kommentaren bestätigt wird, an denen sie getroffen wurde.

| Frage | Ergebnis |
|---|---|
| Themen oder Tonlagen? | Themen 51 von 60 (85 %), Tonlagen 25 von 72 (35 %) |
| Sprache | alles englisch 12 von 24, deutsche Kommentare mit englischen Labels 8, alles deutsch 5 |
| Mustersatz | 13 bis 18 Treffer von 30, die Unterschiede waren klein |
| `multi_label` | mit etwas besser (33 gegen 25 von 72) |
| Kontrolle | `about` mit `multi_label` 5 von 12 |

**Entscheidung (ein Kompromiss):** Themen treffen besser, Tonlagen passen aber besser zu einer Kommentarspalte, weil die Moderation wissen will, wie ein Kommentar gemeint ist. Gewählt wurden deshalb sechs englische Tonlagen-Labels, weil das Modell englisch trainiert ist, mit dem Mustersatz «This comment is about {}.» und `multi_label=True`.

**Einschätzung:** Bei den Tonlagen lag die Trefferquote je nach Variante bei etwa 25 bis 60 %. `agreement` wurde immer erkannt (24 von 24), `hate speech` selten (5 von 24), `spam or off-topic` nie (0 von 24). Die Tests waren klein und liefen je einmal.

## Limitationen und Kommentare

- **Speicherbedarf:** Das Image belegt rund 9,6 GB (komprimiert 3,4 GB, gemessen auf einem Mac mit Apple-Chip), weil `torch` unter Linux auch Grafikkarten-Pakete mitbringt. Das Modell braucht weitere 1,6 GB, insgesamt etwa 11 GB. Eine schlankere Variante nur für die CPU wäre möglich, wurde aber nicht geprüft.
- **Labels:** `spam or off-topic` wurde nie erkannt (auch im Lasttest nicht), `hate speech` selten. Details im Abschnitt «Labelwahl».
- **Warteschlange:** Ohne Obergrenze und ohne Zeitlimit (einfache Variante). Bei Überlast verlängert sich nur die Wartezeit. Das zeigt der Versuch mit steigender Senderate (siehe unten). Kommentare, deren Absender aufgegeben hat, werden trotzdem berechnet. Als nächster Schritt wäre eine begrenzte Warteschlange sinnvoll: Ist sie voll, würde der Dienst mit HTTP 429 antworten, und eine Metrik würde die abgewiesenen Anfragen zählen.
- **Geschwindigkeit in Docker:** Ein Batch mit 8 Kommentaren braucht im Container etwa 3 s, ausserhalb von Docker 0,37 s (eine einzelne Messung). Die Ursache ist ungeklärt.
- **Prototyp:** Eingaben werden nicht geprüft (leere oder sehr lange Kommentare), die Testkommentare sind fest im Lastskript hinterlegt, und Absicherungen wie Guardrails, Zugriffsschutz oder eine Längenbegrenzung fehlen.
- **Test mit steigender Senderate:** Ein zweiter Lasttest schickte eine feste, steigende Rate (1 bis 6 Kommentare pro Sekunde, 6 Minuten), um die Belastungsgrenze zu finden. Der Dienst brach nicht ab. Er blieb bei 2,7 bis 2,9 Kommentaren pro Sekunde, die überschüssigen Anfragen sammelten sich in der Warteschlange (bis etwa 210), und im Dienst traten keine Fehler auf. Nur 15 von 928 Anfragen brachen am k6-Zeitlimit (60 s) ab. Weil Warteschlange und Wartezeit nicht begrenzt sind, wächst bei Überlast die Wartezeit, statt dass der Dienst ausfällt. Der Test ist nicht Teil des Repos und lief nur einmal.
