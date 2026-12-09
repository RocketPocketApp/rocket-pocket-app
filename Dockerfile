FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DB_PATH=/app/data/rocket_pocket.db

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py database.py security_utils.py server.py bot_runner.py entrypoint.py ./

RUN mkdir -p /app/data && useradd -m -u 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["python", "entrypoint.py"]
