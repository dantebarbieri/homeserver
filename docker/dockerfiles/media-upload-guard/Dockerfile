FROM python:3.13-alpine
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY media_upload_guard.py .
RUN mkdir -m 1777 /state
USER 65534:65534
ENTRYPOINT ["python", "-u", "/app/media_upload_guard.py"]
