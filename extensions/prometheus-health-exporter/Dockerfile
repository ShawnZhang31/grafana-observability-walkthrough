FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN set -eu; \
    for attempt in 1 2 3; do \
      pip install --retries 10 --timeout 60 -r requirements.txt && break; \
      [ "${attempt}" -lt 3 ] || exit 1; \
    done; \
    pip cache purge
COPY exporter.py .

EXPOSE 9108
CMD ["python", "exporter.py"]
