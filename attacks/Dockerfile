FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY abuseipdb.py common.py events.py signatures.py ssh_keys.py networks.py collector.py rdns.py server.py ./
COPY cve-paths.json cve-info.json cve-paths-LICENSE.txt ./
COPY static ./static
USER 65534:65534
CMD ["python", "server.py", "--host", "0.0.0.0"]
