FROM python:3.13-alpine
WORKDIR /app
COPY portal.py servers.json /app/
COPY static /app/static
# The cache volume copies this ownership on first mount, so the non-root user can write it.
RUN chmod -R a+rX /app && mkdir -p /cache /feed && chown 65534:65534 /cache
USER 65534:65534
EXPOSE 8080
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "/app/portal.py"]
