ARG PYTHON_BASE_IMAGE=python:3.14.10-alpine3.24@sha256:5862d971d1f0ae26b258cefa4e893556b1d3aba81bd2ff30888704ad378bab67
FROM ${PYTHON_BASE_IMAGE} AS coyote4_dependency_builder
WORKDIR /build
ENV PIP_PROGRESS_BAR=off

RUN apk upgrade --no-cache && apk add --no-cache \
      build-base linux-headers autoconf curl-dev bzip2-dev xz-dev zlib-dev \
      openssl-dev libffi-dev jpeg-dev lcms2-dev freetype-dev
COPY requirements.txt docker/python-constraints.txt ./
RUN pip wheel --no-cache-dir --wheel-dir /wheels -c python-constraints.txt -r requirements.txt && \
    pip install --no-cache-dir --no-index --ignore-installed --find-links=/wheels \
      --prefix=/opt/runtime -c python-constraints.txt -r requirements.txt

FROM ${PYTHON_BASE_IMAGE} AS coyote4_runtime_base
ARG PYTHON_BASE_IMAGE

LABEL base_image="${PYTHON_BASE_IMAGE}"
LABEL about.home="https://github.com/SMD-Bioinformatics-Lund/coyote3"

WORKDIR /app

# Fontconfig and rendering caches use the service-owned temporary filesystem.
ENV XDG_CACHE_HOME=/tmp/coyote4-cache
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_PROGRESS_BAR=off
ARG GIT_COMMIT="unknown"
ARG BUILD_TIME="unknown"
ARG COYOTE4_UID=10001
ARG COYOTE4_GID=10001
ENV GIT_COMMIT=${GIT_COMMIT}
ENV BUILD_TIME=${BUILD_TIME}

RUN apk upgrade --no-cache && apk add --no-cache \
      bash ca-certificates curl libbz2 xz-libs zlib libxml2 libxslt libsasl libldap libffi \
      libjpeg-turbo libpq lcms2 blas openblas glib pango harfbuzz-subset font-dejavu tzdata

COPY requirements.txt .
COPY --from=coyote4_dependency_builder /opt/runtime/ /usr/local/
RUN python -c "from kombu.transport import get_transport_cls; get_transport_cls('redis')"

RUN addgroup -S -g "${COYOTE4_GID}" coyote4 && \
    adduser -D -u "${COYOTE4_UID}" -G coyote4 coyote4 && \
    mkdir -p ./logs ./redis_data && chown -R coyote4:coyote4 /app

FROM ${PYTHON_BASE_IMAGE} AS coyote4_sdk_builder
WORKDIR /build
COPY pyproject.toml release.toml README.md LICENSE.txt COPYRIGHT.txt NOTICE.txt ./
COPY LICENSING.md THIRD_PARTY_NOTICES.md CHANGELOG.md MANIFEST.in package_build.py ./
COPY core/ ./core/
COPY api/ ./api/
COPY adapters/mongo/ ./adapters/mongo/
COPY services/relay/ ./services/relay/
COPY services/demo/ ./services/demo/
COPY scripts/release/build_sdk.py ./scripts/release/build_sdk.py
COPY .release/atlas/ /opt/coyote-atlas/
RUN python scripts/release/build_sdk.py --output-dir /wheels --atlas-artifact /opt/coyote-atlas

FROM coyote4_runtime_base AS coyote4_server_files

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/v1/health',timeout=2).close()"]

COPY --chown=coyote4:coyote4 scripts/ ./scripts/
COPY --chown=coyote4:coyote4 deploy/installer/ ./deploy/installer/
COPY --chown=coyote4:coyote4 CHANGELOG.md README.md LICENSE.txt COPYRIGHT.txt NOTICE.txt ./
COPY --chown=coyote4:coyote4 LICENSING.md THIRD_PARTY_NOTICES.md ./
COPY --chown=coyote4:coyote4 release.toml ./

# Staging and local integration builds can package the current source.
FROM coyote4_server_files AS coyote4_source_install
LABEL coyote4.artifact.mode="source"
COPY --from=coyote4_sdk_builder /wheels/ /opt/coyote4-sdk/
RUN pip install --no-cache-dir --no-deps \
    /opt/coyote4-sdk/coyote_core-*.whl /opt/coyote4-sdk/coyote_server-*.whl \
    /opt/coyote4-sdk/coyote_relay-*.whl \
    /opt/coyote4-sdk/coyote_atlas-*.whl
USER coyote4:coyote4
CMD ["python3", "-m", "uvicorn", "coyote_api.app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]

FROM coyote4_source_install AS coyote4_source_api
USER root
RUN --mount=type=bind,source=docker/finalize-python-runtime.sh,target=/finalize.sh sh /finalize.sh
USER coyote4:coyote4

# Production builds require the retained release wheels and their record.
FROM coyote4_server_files AS coyote4_verified_install
ARG GIT_COMMIT="unknown"
ARG COYOTE4_ARTIFACT_MODE="production"
LABEL coyote4.artifact.mode="${COYOTE4_ARTIFACT_MODE}"
COPY --from=sdk_artifact / /opt/coyote4-sdk/
RUN python scripts/release/verify_sdk_artifact.py \
      --directory /opt/coyote4-sdk --release /app/release.toml \
      --mode "${COYOTE4_ARTIFACT_MODE}" --source-commit "${GIT_COMMIT}" && \
    pip install --no-cache-dir --no-deps \
      /opt/coyote4-sdk/coyote_core-*.whl /opt/coyote4-sdk/coyote_server-*.whl \
      /opt/coyote4-sdk/coyote_relay-*.whl \
      /opt/coyote4-sdk/coyote_atlas-*.whl

USER coyote4:coyote4

CMD ["python3", "-m", "uvicorn", "coyote_api.app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]

# The deployed API and workers use installed wheels.
FROM coyote4_verified_install AS coyote4_verified_api
USER root
RUN --mount=type=bind,source=docker/finalize-python-runtime.sh,target=/finalize.sh sh /finalize.sh
USER coyote4:coyote4

# A separate image adds the guarded demonstration package to the reviewed application.
FROM coyote4_source_install AS demo_source
USER root
RUN --mount=type=bind,source=docker/finalize-python-runtime.sh,target=/finalize.sh \
    pip install --no-cache-dir --no-deps /opt/coyote4-sdk/coyote_demo-*.whl && sh /finalize.sh
USER coyote4:coyote4

FROM coyote4_verified_install AS demo
USER root
RUN --mount=type=bind,source=docker/finalize-python-runtime.sh,target=/finalize.sh \
    pip install --no-cache-dir --no-deps /opt/coyote4-sdk/coyote_demo-*.whl && sh /finalize.sh
USER coyote4:coyote4

# The default build remains the normal application without demonstration code.
FROM coyote4_verified_api AS coyote4_api
