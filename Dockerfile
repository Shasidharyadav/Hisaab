FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HISAAB_MODE=production PORT=8080
WORKDIR /app
COPY requirements.txt requirements-cloud.txt requirements-runtime.txt ./
ARG INSTALL_MANAGED_RUNTIME=0
# Refresh security fixes from the image's configured Debian repositories.
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --upgrade pip \
    && if [ "$INSTALL_MANAGED_RUNTIME" = 1 ]; then python -m pip install --no-cache-dir -r requirements-runtime.txt; else python -m pip install --no-cache-dir -r requirements-cloud.txt; fi \
    && python -m pip check \
    && python -c "import ensurepip,pathlib; [p.unlink() for p in (pathlib.Path(ensurepip.__file__).parent/'_bundled').glob('pip-*.whl')]" \
    && useradd --create-home --uid 10001 appuser
COPY app app
COPY hisaab_agent hisaab_agent
COPY static static
COPY scripts scripts
COPY mobile/lib/l10n/app_en.arb mobile/lib/l10n/app_en.arb
USER appuser
EXPOSE 8080
CMD ["sh","-c","exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log --proxy-headers --forwarded-allow-ips='*' --ws-max-size 65536 --limit-concurrency 40 --timeout-keep-alive 5"]
