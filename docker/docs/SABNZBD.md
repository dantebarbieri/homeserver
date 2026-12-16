# SABnzbd

## Reverse proxy and forwarded headers

SABnzbd 5.2.0 refuses any request that carries `X-Forwarded-For` unless the
sender is trusted. Nginx Proxy Manager always sends that header, so after the
2026-12-15 auto-update `sabnzbd.danteb.com` returned 403 and Uptime Kuma showed
it as down. Sonarr, Radarr and Lidarr were unaffected: they connect directly to
`sabnzbd:8080`.

Production settings in `${DATA}/sabnzbd/config/sabnzbd.ini` (fixed 2026-12-16):

| Setting | Value | Why |
|---------|-------|-----|
| `verify_xff_header` | `1` | Use the real client address from NPM |
| `xff_trusted_hosts` | `192.168.128.0/20, fd2b:92df:1a5b:1::/64` | The `compose_proxy` IPv4 and IPv6 subnets. NPM reaches SABnzbd over both |
| `inet_exposure` | `4` (full web interface, login required for external access) | Once SABnzbd sees real addresses, off-LAN and public-IPv6 visitors count as external. Before 5.2.0 they all looked like NPM's private address |

The `proxy` network's subnets are assigned by Docker, not pinned in
`docker-compose.yml`. If the network is ever recreated, check them with
`docker network inspect compose_proxy` and update `xff_trusted_hosts`.

SABnzbd rewrites `sabnzbd.ini` when it shuts down. Change these settings in
Config → Special or Config → General, or stop the container before editing
the file.

Symptoms of a mismatch, in `docker logs sabnzbd`:

- `X-Forwarded-For received while verify_xff_header is off`, or
  `... which is not in xff_trusted_hosts`: the proxy address is not trusted.
- `External internet access denied` (403 page): `inet_exposure` is too strict.
