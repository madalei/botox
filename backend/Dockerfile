FROM python:3.11-slim

WORKDIR /app

# Install system deps needed by psycopg2-binary and ccxt
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
# Outils en ligne de commande, ex. docker compose exec backend python scripts/check_coinbase_key.py --role server
COPY scripts/ ./scripts/

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]