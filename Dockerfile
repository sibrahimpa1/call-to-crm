FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi<0.130" "uvicorn<0.40"
COPY debrief ./debrief
COPY web ./web
ENV DEBRIEF_SERVICE=1 DEBRIEF_DB=/app/var/debrief.db
RUN mkdir -p /app/var
EXPOSE 8000
CMD ["uvicorn", "debrief.api:app", "--host", "0.0.0.0", "--port", "8000"]
