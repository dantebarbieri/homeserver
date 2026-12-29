FROM python:3.13-alpine
COPY requirements.txt abrp_bridge.py /app/
RUN pip install --no-cache-dir -r /app/requirements.txt && chmod -R a+rX /app
WORKDIR /app
# Fail the build (an update then keeps the previous image) if a non-root user can't import the app.
RUN python -c "import os; os.setgroups([]); os.setgid(65534); os.setuid(65534); import abrp_bridge"
HEALTHCHECK --interval=5m --timeout=15s --start-period=30m \
  CMD python abrp_bridge.py healthcheck
ENTRYPOINT ["python", "-u", "abrp_bridge.py"]
