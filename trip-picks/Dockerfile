FROM python:3.13-alpine
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=ghcr.io/astral-sh/uv:0.9.13 /uv /usr/local/bin/uv
COPY requirements.txt .
RUN uv venv && uv pip install --no-cache -r requirements.txt
ENV PATH="/app/.venv/bin:$PATH"
COPY app.py .
COPY web web
RUN chmod -R a+rX /app
USER 65534:65534
EXPOSE 8080
CMD ["python", "app.py"]
