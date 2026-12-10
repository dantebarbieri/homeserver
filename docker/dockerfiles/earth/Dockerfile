FROM itzg/minecraft-server:java21

USER root
COPY update.py /opt/earth/update.py
# Compose disables this build's cache so the existing nightly build checks releases.
RUN python3 /opt/earth/update.py resolve
ENTRYPOINT ["python3", "/opt/earth/update.py", "start"]
