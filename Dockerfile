# Python 3.12 Alpine candidate validated by the three-variant comparison workflow.
# Keep this digest pinned; reviewed Dependabot proposals and apk upgrade intake patches.
FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89 AS patched
RUN apk upgrade --no-cache
FROM patched AS build
WORKDIR /build
COPY requirements.txt requirements-cloud.txt requirements-runtime.txt ./
ARG INSTALL_MANAGED_RUNTIME=0
ARG LOCAL_ONLY=0
RUN python -m venv /venv \
    && /venv/bin/python -m pip install --no-cache-dir --upgrade pip \
    && if [ "$LOCAL_ONLY" = 1 ]; then /venv/bin/python -m pip install --no-cache-dir -r requirements.txt; elif [ "$INSTALL_MANAGED_RUNTIME" = 1 ]; then /venv/bin/python -m pip install --no-cache-dir -r requirements-runtime.txt; else /venv/bin/python -m pip install --no-cache-dir -r requirements-cloud.txt; fi \
    && /venv/bin/python -m pip check \
    && /venv/bin/python -m pip uninstall -y pip
FROM patched AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HISAAB_MODE=production PORT=8080 PATH=/venv/bin:/usr/local/bin:/usr/bin:/bin
WORKDIR /app
# Remove package installers and their obsolete bundled wheels from the runtime.
RUN python -m pip uninstall -y pip setuptools wheel \
    && python -c "import ensurepip,pathlib; [p.unlink() for p in (pathlib.Path(ensurepip.__file__).parent/'_bundled').glob('*.whl')]" \
    && mkdir -p /data \
    && chown 65532:65532 /data
COPY --from=build /venv /venv
COPY app app
COPY hisaab_agent hisaab_agent
COPY static static
COPY scripts scripts
COPY mobile/lib/l10n/app_en.arb mobile/lib/l10n/app_en.arb
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/venv/bin/python"]
CMD ["-m","app.serve"]
