FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HISAAB_MODE=production PORT=8080
WORKDIR /app
COPY requirements.txt requirements-cloud.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt && pip check && useradd --create-home --uid 10001 appuser
COPY app app
COPY hisaab_agent hisaab_agent
COPY static static
COPY scripts scripts
USER appuser
EXPOSE 8080
CMD ["sh","-c","exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*' --ws-max-size 65536 --limit-concurrency 40 --timeout-keep-alive 5"]
