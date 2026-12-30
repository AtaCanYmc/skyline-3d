# The HTTP API as a container. docs/API.md explains how to run it.
FROM python:3.15-slim AS build
WORKDIR /source
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /dist .

FROM python:3.15-slim
RUN --mount=type=bind,from=build,source=/dist,target=/dist \
    pip install --no-cache-dir "$(ls /dist/*.whl)[api]"
RUN useradd --create-home --uid 10001 app \
    && install --directory --owner app --group app /home/app/.cache
USER app
WORKDIR /home/app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["python", "-c", \
    "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"]
# Only the published port is reachable from outside. The host name of each request is checked.
ENTRYPOINT ["skyline-3d-api", "--host", "0.0.0.0"]
