FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.115,<0.120" "uvicorn[standard]>=0.32,<0.40" "asyncpg>=0.30,<0.31" \
    "prometheus-client>=0.21,<0.23" "prometheus-fastapi-instrumentator>=7.0,<8" \
 && useradd --create-home --uid 10001 app
COPY main.py .
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
