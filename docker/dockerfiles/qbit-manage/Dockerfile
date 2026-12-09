# qbit_manage 5.0.0, revision c38da4500cb1315d53d5440c5eded55d2150b56b.
FROM ghcr.io/stuffanthings/qbit_manage:v5.0.0@sha256:42eb8c7071f753192c7fbc55e398228fc803a25ca70f810d3fae0db3e8896c51

ENV QBT_DRY_RUN=true

# qbit_manage refuses qBittorrent versions newer than its bundled qbittorrent-api
# knows about, while qBittorrent itself tracks :latest. Install the newest
# qbittorrent-api on every build so the nightly `docker compose build --pull`
# follows qBittorrent. ADD of the PyPI metadata busts the layer cache only when
# a new release is published. If anything below fails, the build fails and the
# previous image keeps running.
ADD https://pypi.org/pypi/qbittorrent-api/json /tmp/qbittorrent-api.json
RUN bundled="$(python3 -c 'from qbittorrentapi import Version; print(Version.latest_supported_app_version())')" \
    && pip install --no-cache-dir --upgrade qbittorrent-api \
    && rm /tmp/qbittorrent-api.json \
    && cd /app && python3 -c "import modules.qbittorrent" \
    && python3 -c "from qbittorrentapi import Version; import sys; print('qbittorrent-api supports up to', Version.latest_supported_app_version()); sys.exit(not Version.is_app_version_supported('$bundled'))"

COPY patch_inactivity_policy.py /usr/local/libexec/qbit-manage-policy/
COPY tests /usr/local/libexec/qbit-manage-policy/tests/

RUN python3 /usr/local/libexec/qbit-manage-policy/patch_inactivity_policy.py /app \
    && PYTHONDONTWRITEBYTECODE=1 QBIT_MANAGE_SOURCE_ROOT=/app QBIT_MANAGE_REQUIRE_PATCHED=1 \
       python3 -m unittest discover -s /usr/local/libexec/qbit-manage-policy/tests -v
