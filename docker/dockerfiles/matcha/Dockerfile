FROM itzg/minecraft-server:latest

USER root
COPY update.py /opt/matcha/update.py
# Compose disables this build's cache so the existing nightly build checks releases.
RUN python3 /opt/matcha/update.py resolve
ENTRYPOINT ["python3", "/opt/matcha/update.py", "start"]
