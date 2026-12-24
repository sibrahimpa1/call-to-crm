FROM python:3.12-slim
WORKDIR /app
COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt
COPY debrief ./debrief
ENV DEBRIEF_SERVICE=1 DEBRIEF_DB=/app/var/debrief.db PYTHONUNBUFFERED=1
RUN useradd --uid 10001 --no-create-home app && mkdir -p /app/var && chown app /app/var
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"]
CMD ["uvicorn", "debrief.api:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "20"]
