# wake-web: the wake.danteb.com PWA + JSON API (docker/docs/WAKE-WEB.md).
# Native rather than a container: Wake-on-LAN needs a broadcast on bond0's
# LAN. NPM reaches it over its dedicated br-wake-web bridge
# (docker/compose.core.yml), the only interface this module opens 8787 on.
{ pkgs, inputs, ... }:

let
  port = 8787;
  stateDir = "/var/lib/wake-web";
  # Tile pictures that Dante drops in by hand (docker/docs/WAKE-WEB.md). They are
  # root-owned, so the service can read them but not change them.
  iconsDir = "/var/lib/wake-web-icons";
in
{
  users.groups.wake-web = { };
  users.users.wake-web = {
    isSystemUser = true;
    group = "wake-web";
    # ssh resolves ~ from passwd; nothing else lives here.
    home = stateDir;
    shell = "${pkgs.shadow}/bin/nologin";
  };

  networking.firewall.interfaces."br-wake-web".allowedTCPPorts = [ port ];

  systemd.tmpfiles.rules = [ "d ${iconsDir} 0755 root root -" ];

  systemd.services.wake-web = {
    description = "wake-web: Wake-on-LAN, status and sleep PWA";
    wantedBy = [ "multi-user.target" ];
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    # wake reads this machine's own uptime with `sh -c`, found through PATH.
    path = [ pkgs.openssh pkgs.bash ];
    environment = {
      # 0.0.0.0 because br-wake-web only exists once Docker starts; the
      # firewall rule above is what limits who can connect.
      WAKE_WEB_LISTEN = "0.0.0.0:${toString port}";
      WAKE_WEB_INSTANCE = "calcifer";
      # NPM overwrites Remote-User with Authelia's answer; anything that
      # reaches the port without it is refused.
      WAKE_WEB_REQUIRE_REMOTE_USER = "true";
      WAKE_WEB_SSH_IDENTITY = "${stateDir}/id_ed25519";
      # No-Face's tailnet-only copy, which the PWA uses while calcifer is down.
      WAKE_WEB_FALLBACK_URL = "https://no-face.tail6bd558.ts.net";
      WAKE_WEB_ICONS_DIR = iconsDir;
    };
    serviceConfig = {
      Type = "simple";
      User = "wake-web";
      Group = "wake-web";
      # The per-host sleep/uptime key never leaves this directory. Its public
      # half is installed by hand on each target (docker/docs/WAKE-WEB.md), and
      # logged on every start so it can be read without sudo.
      ExecStartPre = pkgs.writeShellScript "wake-web-keygen" ''
        [ -e ${stateDir}/id_ed25519 ] ||
          ${pkgs.openssh}/bin/ssh-keygen -q -t ed25519 -N "" \
            -C "wake-web@calcifer" -f ${stateDir}/id_ed25519
        echo "public key: $(cat ${stateDir}/id_ed25519.pub)"
      '';
      ExecStart = "${inputs.wake-web.packages.${pkgs.stdenv.hostPlatform.system}.default}/bin/wake-web";
      # Optional local overrides (WAKE_WEB_*), e.g. while testing.
      EnvironmentFile = "-${stateDir}/env";
      Restart = "on-failure";
      RestartSec = 5;
      StateDirectory = "wake-web";
      StateDirectoryMode = "0700";
      UMask = "0077";
      NoNewPrivileges = true;
      ProtectSystem = "strict";
      ProtectHome = true;
      PrivateTmp = true;
      PrivateDevices = true;
      ProtectKernelTunables = true;
      ProtectKernelModules = true;
      ProtectKernelLogs = true;
      ProtectControlGroups = true;
      ProtectClock = true;
      ProtectHostname = true;
      RestrictNamespaces = true;
      RestrictRealtime = true;
      RestrictSUIDSGID = true;
      LockPersonality = true;
      MemoryDenyWriteExecute = true;
      CapabilityBoundingSet = "";
      SystemCallArchitectures = "native";
      SystemCallFilter = [ "@system-service" "~@privileged" ];
      # AF_NETLINK: wake lists interface MACs to recognize its own host.
      RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" "AF_NETLINK" ];
    };
  };
}
