FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BEAC_HOST=0.0.0.0 \
    BEAC_PORT=8050 \
    BEAC_DATA_DIR=/data \
    BEAC_LOG_DIR=/data/logs

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY tests ./tests
COPY data/samples /app/samples

RUN useradd --create-home --uid 1000 beac && mkdir -p /data && chown -R beac:beac /data /app
USER beac
VOLUME ["/data"]
EXPOSE 8050

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ.get('BEAC_PORT','8050'))" || exit 1

# Dashboard + watchdog du dossier /data/uploads (processus unique)
CMD ["python", "-m", "app", "serve", "--host", "0.0.0.0"]
