# The API and the worker. They share one build; only the worker can start sandboxes.
FROM python:3.15-slim AS build
WORKDIR /src
COPY requirements.lock ./
RUN python -m venv /opt/envproof \
 && /opt/envproof/bin/pip install --no-cache-dir --disable-pip-version-check --require-hashes -r requirements.lock
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# hatchling is pinned here because build isolation would otherwise fetch any version.
RUN python -m venv /opt/build && /opt/build/bin/pip install --no-cache-dir hatchling==1.27.0 \
 && /opt/build/bin/pip wheel --no-deps --no-build-isolation --wheel-dir /wheel . \
 && /opt/envproof/bin/pip install --no-cache-dir --no-deps /wheel/*.whl

FROM python:3.15-slim AS base
ENV PATH=/opt/envproof/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin envproof
COPY --from=build /opt/envproof /opt/envproof
USER 10001

FROM base AS worker
USER root
RUN --mount=type=tmpfs,target=/var/lib/apt/lists \
    apt-get update && apt-get install -y --no-install-recommends git
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
USER 10001
ENV HOME=/tmp
CMD ["envproof-server", "worker"]

FROM base AS api
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]
CMD ["envproof-server", "serve", "--host", "0.0.0.0"]
