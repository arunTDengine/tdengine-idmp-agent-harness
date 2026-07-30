FROM python:3.12-slim

WORKDIR /app
COPY . /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    BATCH_SIZE=6 \
    INTERVAL_SECONDS=120 \
    ALLOW_WRITE=0

RUN chmod +x /app/run.sh \
 && mkdir -p /app/data /app/logs

# Expect IDMP_URL + credentials at runtime
ENTRYPOINT ["./run.sh"]
CMD ["daemon"]
