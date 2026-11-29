# Production Docker Image for TTS & Listening Exam Web Studio
# Compatible with Render, Railway, Fly.io, Hugging Face Spaces, and any Docker host
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080

# Install ffmpeg for pydub audio stitching and MP3 export
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install lightweight web dependencies first (better layer caching)
COPY requirements-web.txt ./
RUN pip install --no-cache-dir -r requirements-web.txt

# Copy application source
COPY web_server.py ./
COPY tts_engine/ ./tts_engine/
COPY web/ ./web/
COPY presets/ ./presets/

# Create runtime output directory
RUN mkdir -p /app/output/emretts/saved && chmod -R 777 /app/output

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", 8080)}/health')" || exit 1

CMD ["python", "web_server.py"]
