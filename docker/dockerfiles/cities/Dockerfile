FROM itzg/minecraft-server:java25

USER root
COPY update.py /opt/cities/update.py
# Compose disables this build's cache so the existing nightly build checks releases.
RUN python3 /opt/cities/update.py resolve
ENTRYPOINT ["python3", "/opt/cities/update.py", "start"]
