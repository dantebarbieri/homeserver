#!/bin/sh
# Runs as _wakeweb from com.danteb.wake-web. /etc/wake-web/env (0400, root-
# managed) holds WAKE_IPMI_USER and IPMI_PASSWORD for the BMC's operator
# account, so they stay out of the world-readable plist.
set -eu
if [ -r /etc/wake-web/env ]; then
    set -a
    . /etc/wake-web/env
    set +a
fi
exec /usr/local/bin/wake-web \
    --listen 127.0.0.1:8787 \
    --instance no-face \
    --allowed-origin https://wake.danteb.com \
    --require-remote-user \
    --user-header Tailscale-User-Login \
    --ssh-identity /var/lib/wake-web/id_ed25519 \
    --icons-dir /usr/local/share/wake-web/icons
