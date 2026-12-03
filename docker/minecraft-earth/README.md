# Earth Platform server config

`earthplatform-common.toml` is mounted read-only at `/config`; itzg copies it into
the world volume's `config/` on start. Only non-default settings are listed:

- `defaultHome` / `defaultProjection`: Austin, Texas on the BuildTheEarth
  projection. Both are written into the world when it is first created, so
  editing them later does not move an existing world.
- `anyoneCanTravel`: lets whitelisted non-operators use `/earth goto`.

Everything else (8 GiB download cache, no web map, no satellite imagery) is the
upstream default. See `../docs/MINECRAFT.md`.
