# Build dependencies with the same Python ABI and Debian generation as runtime.
FROM python:3.13-slim-trixie AS build
WORKDIR /build
COPY requirements.txt requirements-cloud.txt requirements-runtime.txt ./
ARG INSTALL_MANAGED_RUNTIME=0
ARG LOCAL_ONLY=0
RUN ln -sf /usr/local/bin/python /usr/bin/python && /usr/bin/python -m venv /venv \
    && /venv/bin/python -m pip install --no-cache-dir --upgrade pip \
    && if [ "$LOCAL_ONLY" = 1 ]; then /venv/bin/python -m pip install --no-cache-dir -r requirements.txt; elif [ "$INSTALL_MANAGED_RUNTIME" = 1 ]; then /venv/bin/python -m pip install --no-cache-dir -r requirements-runtime.txt; else /venv/bin/python -m pip install --no-cache-dir -r requirements-cloud.txt; fi \
    && /venv/bin/python -m pip check \
    && /venv/bin/python -m pip uninstall -y pip
RUN mkdir -p /data && chown 65532:65532 /data
# No shell, apt, build tools or pip in the production runtime.
FROM gcr.io/distroless/python3-debian13:nonroot
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HISAAB_MODE=production PORT=8080 PATH=/venv/bin:/usr/bin:/bin
WORKDIR /app
COPY --from=build /venv /venv
COPY --from=build --chown=65532:65532 /data /data
COPY app app
COPY hisaab_agent hisaab_agent
COPY static static
COPY scripts scripts
COPY mobile/lib/l10n/app_en.arb mobile/lib/l10n/app_en.arb
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/venv/bin/python"]
CMD ["-m","app.serve"]
