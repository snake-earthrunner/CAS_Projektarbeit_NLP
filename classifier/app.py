"""
Dienst zum Einsortieren von Kommentaren der Zeitung «30Sekunden».
Microbatching und Prometheus-Metriken. Die Metriken stehen unter /metrics.
"""
import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app
from pydantic import BaseModel
from transformers import pipeline

# --- 1. Einstellungen (Begründung: README, Abschnitt «Labelwahl») ---
MODELL = "facebook/bart-large-mnli"
LABELS = ["factual criticism", "agreement", "insult", "hate speech", "sarcasm", "spam or off-topic"]
MUSTERSATZ = "This comment is about {}."
FENSTER = 0.2     # Sekunden: so lange sammelt der Batcher nach dem ersten Kommentar
MAX_BATCH = 8     # Kommentare: so viele passen höchstens in einen Batch

# --- 2. Metriken. Prometheus holt sie bei /metrics ab (Erklärung: README) ---
# Zeitbereiche in Sekunden für alle Zeit-Histogramme. Sie reichen bis 60 s, damit auch lange Wartezeiten bei potentieller Überlast gemessen werden.
ZEITBEREICHE = [0.05, 0.1, 0.25, 0.5, 1, 2, 3, 4, 5, 7.5, 10, 15, 20, 30, 60]
KOMMENTARE = Counter("comments_classified_total", "Klassifizierte Kommentare")
BATCHES = Counter("batches_processed_total", "Erfolgreich verarbeitete Batches")
BATCH_GROESSE = Histogram("batch_size", "Kommentare pro Batch",
                          buckets=list(range(1, MAX_BATCH + 1)))
RECHENZEIT = Histogram("batch_inference_duration_seconds", "Rechenzeit pro Batch",
                       buckets=ZEITBEREICHE)
WARTEZEIT = Histogram("batch_wait_time_seconds", "Wartezeit pro Kommentar in der Warteschlange",
                      buckets=ZEITBEREICHE)
WARTESCHLANGE_GROESSE = Gauge("microbatch_queue_size", "Kommentare, die gerade warten")
NACH_LABEL = Counter("comments_classified_by_label_total", "Klassifizierte Kommentare pro Label", ["label"])
# Erweiterte Metriken:
AUSLOESER = Counter("batch_trigger_total", "Batches nach Auslöser (window oder max_size)", ["reason"])
FEHLER = Counter("classification_errors_total", "Batches, bei denen die Klassifizierung fehlschlug")
GESAMTDAUER = Histogram("request_duration_seconds", "Dauer von Eintreffen bis Antwort",
                        buckets=ZEITBEREICHE)

# --- 3. Modell laden. Das passiert einmal beim Start des Dienstes, nicht bei jeder Anfrage. ---
klassifizierer = pipeline("zero-shot-classification", model=MODELL)

# --- 4. Die Warteschlange. Hier warten Kommentare auf den Batcher. ---
warteschlange = asyncio.Queue()   # Einträge: (text, zukunft, eingangszeit)
# Der Gauge fragt die Warteschlange bei jedem Abruf von /metrics selbst nach ihrer Länge.
WARTESCHLANGE_GROESSE.set_function(warteschlange.qsize)


def klassifiziere(texte):
    """Rechnet alle Texte in einem Modellaufruf. Gibt pro Text (Label, Score) zurück."""
    ergebnisse = klassifizierer(
        texte, LABELS, hypothesis_template=MUSTERSATZ, multi_label=True,
        batch_size=MAX_BATCH * len(LABELS),   # alle Paare "Kommentar + Label" eines Batches in einem Rechengang
    )
    # Die Pipeline sortiert die Labels nach Score. Platz 1 ist das wahrscheinlichste Label.
    return [(erg["labels"][0], round(erg["scores"][0], 2)) for erg in ergebnisse]


# --- 5. Der Batcher: läuft im Hintergrund und arbeitet die Warteschlange ab ---
async def batcher():
    while True:
        # a) Auf den ersten Kommentar warten. Mit ihm startet das Zeitfenster.
        batch = [await warteschlange.get()]
        ende = time.monotonic() + FENSTER

        # b) Weitere Kommentare einsammeln, bis das Fenster abläuft oder der Batch voll ist.
        while len(batch) < MAX_BATCH:
            rest = ende - time.monotonic()
            if rest <= 0:
                break
            try:
                batch.append(await asyncio.wait_for(warteschlange.get(), timeout=rest))
            except asyncio.TimeoutError:
                break

        # Metriken zum Auslöser (voll = max_size, sonst window) und zur Wartezeit je Kommentar.
        start = time.monotonic()
        AUSLOESER.labels(reason="max_size" if len(batch) == MAX_BATCH else "window").inc()
        for _, _, eingang in batch:
            WARTEZEIT.observe(start - eingang)

        # c) Alle gemeinsam klassifizieren. In einem Thread, damit der Dienst nicht blockiert.
        try:
            ergebnisse = await asyncio.to_thread(klassifiziere, [text for text, _, _ in batch])
        except Exception as fehler:
            FEHLER.inc()
            # Sonst würden wartende Anfragen nie eine Antwort erhalten.
            for _, zukunft, _ in batch:
                if not zukunft.done():
                    zukunft.set_exception(fehler)
            continue

        # Metriken zum erfolgreichen Batch.
        RECHENZEIT.observe(time.monotonic() - start)
        BATCHES.inc()
        BATCH_GROESSE.observe(len(batch))
        KOMMENTARE.inc(len(batch))

        # d) Jeder wartenden Anfrage ihr Ergebnis geben.
        for (_, zukunft, _), (label, score) in zip(batch, ergebnisse):
            NACH_LABEL.labels(label=label).inc()
            if not zukunft.done():
                zukunft.set_result((label, score))


# --- 6. Den Batcher beim Start des Dienstes starten, beim Beenden stoppen ---
@asynccontextmanager
async def lebenszyklus(app):
    aufgabe = asyncio.create_task(batcher())
    yield
    aufgabe.cancel()


app = FastAPI(lifespan=lebenszyklus)
app.mount("/metrics", make_asgi_app())   # stellt die Metriken unter /metrics bereit


# --- 7. Form der Anfrage und der Antwort ---
class Anfrage(BaseModel):
    comment: str


class Antwort(BaseModel):
    comment: str
    label: str
    score: float


# --- 8. Der Endpoint: legt den Kommentar in die Warteschlange und wartet auf das Ergebnis ---
@app.post("/classify", response_model=Antwort)
async def classify(anfrage: Anfrage):
    eingang = time.monotonic()        # Eintreffzeit, daraus wird die Wartezeit berechnet
    zukunft = asyncio.get_running_loop().create_future()
    await warteschlange.put((anfrage.comment, zukunft, eingang))
    label, score = await zukunft      # hier wartet die Anfrage, bis der Batcher sie beantwortet
    GESAMTDAUER.observe(time.monotonic() - eingang)
    return Antwort(comment=anfrage.comment, label=label, score=score)
