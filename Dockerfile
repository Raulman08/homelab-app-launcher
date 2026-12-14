# Lanzador - standard library only, no dependencies
FROM python:3.12-alpine
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY app.py ./
COPY static ./static
# Runs as uid 1000. The host data dir mounted on /app/data must be writable by uid 1000.
RUN mkdir -p /app/data && chown 1000:1000 /app/data
USER 1000:1000
VOLUME ["/app/data"]
CMD ["python", "-u", "app.py"]
