#!/bin/sh
# Forced command for calcifer's wake-web key in No-Face's authorized_keys
# (docker/docs/WAKE-WEB.md). Prints `<secs since boot> <secs since waking>
# boot|resume`. It must match wake's macOS uptime probe (MACOS_UPTIME in
# src/presets.rs, wake v0.4.0); update it when wake changes that command.
/usr/sbin/sysctl -n kern.boottime kern.waketime |
    /usr/bin/awk -v now="$(/bin/date +%s)" \
        'NR == 1 { b = $4 + 0 } NR == 2 { w = $4 + 0 }
         END { if (w > b) print now - b, now - w, "resume"; else print now - b, now - b, "boot" }'
