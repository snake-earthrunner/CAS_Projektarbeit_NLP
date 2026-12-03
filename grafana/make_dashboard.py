"""
Erzeugt das Grafana-Dashboard als JSON-Datei: grafana/dashboards/classifier.json
Aufruf (im Hauptordner): python3 grafana/make_dashboard.py
Neue Panels: einen Eintrag in PANELS ergänzen und das Skript neu laufen lassen.
"""
import json
from pathlib import Path

TITEL = "30Sekunden Classifier (automatisch)"
DATENQUELLE = {"type": "prometheus", "uid": "prometheus"}   # uid aus grafana/provisioning/datasources/prometheus.yml

# Grösse der Panels. Das Dashboard hat 24 Spalten, Breite 8 ergibt 3 Panels pro Zeile.
PANEL_BREITE = 8
PANEL_HOEHE = 6

# Jedes Panel: Titel, Abfrage (PromQL), Beschriftung der Linie, Beschriftung der Y-Achse (steht einmal an der Achse), Nachkommastellen, Beschreibung
PANELS = [
    {"title": "Virtuelle Nutzer (k6)",
     "expr": "k6_vus",
     "legend": "Nutzer", "axis": "Nutzer", "decimals": 0,
     "description": "Wie viele virtuelle Nutzer k6 gerade gleichzeitig Kommentare schickt. Zeigt die Phasen des Lasttests: Hochfahren, Dauerlast, Spitze, Abbau. Ohne laufenden Test ist das Panel leer."},
    {"title": "Kommentare pro Sekunde",
     "expr": "rate(comments_classified_total[1m])",
     "legend": "Kommentare pro Sekunde", "axis": "Kommentare pro Sekunde", "decimals": 2,
     "description": "Wie viele Kommentare der Dienst pro Sekunde erfolgreich klassifiziert (Durchsatz). Rechnung: rate(comments_classified_total[1m]) nimmt den Zähler und berechnet, wie stark er in der letzten Minute pro Sekunde gestiegen ist."},
    {"title": "Batches pro Minute",
     "expr": "rate(batches_processed_total[1m]) * 60",
     "legend": "Batches pro Minute", "axis": "Batches pro Minute", "decimals": 1,
     "description": "Wie oft der Dienst pro Minute das Modell aufruft. Jeder fertig berechnete Batch ist ein Aufruf, egal wie viele Kommentare darin waren. Rechnung: rate(batches_processed_total[1m]) * 60 nimmt den Anstieg des Zählers in der letzten Minute pro Sekunde und rechnet ihn auf eine Minute um."},
    {"title": "Durchschnittliche Batch-Grösse",
     "expr": "rate(batch_size_sum[1m]) / rate(batch_size_count[1m])",
     "legend": "Durchschnittliche Batch-Grösse", "axis": "Kommentare pro Batch", "decimals": 1,
     "description": "Wie viele Kommentare im Schnitt in einem Batch gerechnet werden. Je höher, desto besser wirkt das Microbatching (höchstens 8). Rechnung: batch_size_sum zählt alle Kommentare in Batches, batch_size_count zählt die Batches. Geteilt ergibt das den Schnitt pro Batch."},
    {"title": "p95 Inference-Latenz",
     "expr": "histogram_quantile(0.95, rate(batch_inference_duration_seconds_bucket[5m]))",
     "legend": "p95 Rechenzeit pro Batch", "axis": "Sekunden", "decimals": 2,
     "description": "Wie lange das Modell für einen Batch braucht, ohne die langsamsten 5 %. 95 von 100 Batches waren schneller als dieser Wert. Der Wert ist eine Schätzung aus den Zeitbereichen (Buckets) des Histogramms."},
    {"title": "p95 Batch-Wartezeit",
     "expr": "histogram_quantile(0.95, rate(batch_wait_time_seconds_bucket[5m]))",
     "legend": "p95 Wartezeit pro Kommentar", "axis": "Sekunden", "decimals": 2,
     "description": "Wie lange ein Kommentar in der Warteschlange wartet, bis sein Batch startet, ohne die längsten 5 %. Ein Teil davon ist das Zeitfenster von 200 ms. Der Wert ist eine Schätzung aus den Zeitbereichen des Histogramms."},
    {"title": "Queue-Grösse",
     "expr": "microbatch_queue_size",
     "legend": "wartende Kommentare", "axis": "Kommentare", "decimals": 0,
     "description": "Wie viele Kommentare in diesem Moment in der Warteschlange stehen und auf den Batcher warten. Der Wert kann steigen und sinken (Gauge)."},
    {"title": "Kommentare nach Label",
     "expr": "sum by (label) (rate(comments_classified_by_label_total[5m]))",
     "legend": "{{label}}", "axis": "Kommentare pro Sekunde", "decimals": 2,
     "description": "Wie viele Kommentare pro Sekunde in jede Kategorie einsortiert werden, im Schnitt der letzten 5 Minuten. Pro Label gibt es eine Linie."},
    {"title": "Batches nach Auslöser",
     "expr": "sum by (reason) (rate(batch_trigger_total[1m])) * 60",
     "legend": "{{reason}}", "axis": "Batches pro Minute", "decimals": 1,
     "description": "Was die Batches gestartet hat: window = das Zeitfenster von 200 ms ist abgelaufen, max_size = der Batch war mit 8 Kommentaren voll. Unter wenig Last überwiegt window, unter viel Last max_size."},
    {"title": "Fehler pro Minute",
     "expr": "rate(classification_errors_total[1m]) * 60",
     "legend": "Fehler pro Minute", "axis": "Fehler pro Minute", "decimals": 1,
     "description": "Wie viele Batches pro Minute bei der Klassifizierung fehlschlugen. Im Normalbetrieb ist der Wert 0."},
    {"title": "p95 Gesamtdauer pro Anfrage",
     "expr": "histogram_quantile(0.95, rate(request_duration_seconds_bucket[5m]))",
     "legend": "p95 Gesamtdauer", "axis": "Sekunden", "decimals": 2,
     "description": "Wie lange eine Anfrage vom Eintreffen bis zur Antwort braucht, ohne die langsamsten 5 %. Das ist Wartezeit plus Rechenzeit, also die Dauer, die der Leser der Zeitung spürt."},
]


def baue_panel(nummer, p):
    """Baut aus einem Eintrag der Liste ein Zeitreihen-Panel. Die Anordnung folgt PANEL_BREITE und PANEL_HOEHE."""
    pro_zeile = 24 // PANEL_BREITE
    spalte = (nummer - 1) % pro_zeile
    zeile = (nummer - 1) // pro_zeile
    feld = {"custom": {"axisLabel": p["axis"]}, "min": 0}     # Beschriftung der Y-Achse, einmal; unten fest bei 0, oben automatisch
    if p["decimals"] is not None:
        feld["decimals"] = p["decimals"]
    return {
        "id": nummer,
        "type": "timeseries",
        "title": p["title"],
        "description": p["description"],
        "datasource": DATENQUELLE,
        "gridPos": {"h": PANEL_HOEHE, "w": PANEL_BREITE, "x": PANEL_BREITE * spalte, "y": PANEL_HOEHE * zeile},
        "targets": [{"refId": "A", "datasource": DATENQUELLE, "expr": p["expr"], "legendFormat": p["legend"]}],
        "fieldConfig": {"defaults": feld, "overrides": []},
        "options": {"legend": {"showLegend": True, "displayMode": "list", "placement": "bottom"}},
    }


dashboard = {
    "uid": "classifier-30s",
    "title": TITEL,
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 1,
    "refresh": "5s",
    "time": {"from": "now-15m", "to": "now"},
    "panels": [baue_panel(i, p) for i, p in enumerate(PANELS, start=1)],
}

ziel = Path(__file__).parent / "dashboards" / "classifier.json"
ziel.parent.mkdir(exist_ok=True)
ziel.write_text(json.dumps(dashboard, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"{len(PANELS)} Panels geschrieben nach {ziel}")
