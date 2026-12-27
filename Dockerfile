# One image for everything. On its own it runs the whole app (python run.py).
# docker-compose.yml starts the same image three times, once per service.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src HOST=0.0.0.0 PORT=8501
RUN useradd --create-home app
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app . .
RUN mkdir -p storage && chown app storage
USER app
# Put the embedding model and the policy index in the image, so starting needs no download.
RUN python -m rag.ingest

EXPOSE 8501
CMD ["python", "run.py"]
