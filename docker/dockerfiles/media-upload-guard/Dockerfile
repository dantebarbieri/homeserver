FROM python:3.13-alpine
COPY --from=ghcr.io/astral-sh/uv:0.9.13 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /app
COPY requirements.txt .
RUN uv venv /opt/venv && uv pip install --python /opt/venv/bin/python --no-cache -r requirements.txt
COPY media_upload_guard.py .
RUN mkdir -m 1777 /state
USER 65534:65534
ENTRYPOINT ["python", "-u", "/app/media_upload_guard.py"]
