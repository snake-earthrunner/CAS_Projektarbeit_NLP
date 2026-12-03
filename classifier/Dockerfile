# Basis: fertiges Python-Image
FROM python:3.13-slim

# Arbeitsordner im Container
WORKDIR /app

# Zuerst nur requirements.txt kopieren und installieren.
# So muss Docker die Pakete nicht neu laden, wenn nur app.py geändert wird.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Dann den Dienst kopieren
COPY app.py .

# Hugging Face speichert das Modell hier. docker-compose.yml bindet hier das Volume `modell-cache` ein.
ENV HF_HOME=/models

# Port, auf dem der Dienst lauscht
EXPOSE 8080

# Start. Mit 0.0.0.0, damit der Dienst auch von ausserhalb des Containers erreichbar ist.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
