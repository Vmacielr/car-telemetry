FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY simulator.py .

# Ne pas tourner en root dans le conteneur
RUN useradd --create-home --uid 10001 sim
USER sim

CMD ["python", "simulator.py"]
