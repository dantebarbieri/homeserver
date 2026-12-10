# Keeps the Minecraft Cities worlds in step with the server. The nightly Docker
# update moves minecraft-cities-server to each new Minecraft release; the next
# morning this regenerates every city with the newest Arnis (hours), installs the
# worlds once nobody is online, then builds Distant Horizons LODs around the spawns.
# See docker/docs/MINECRAFT.md ("Updates").
{ pkgs, ... }:

let
  dir = "/srv/homeserver/docker";
  tools = with pkgs; [ bash coreutils curl docker findutils gawk gnugrep gnused jq systemd util-linux ];
in
{
  systemd.services.minecraft-cities-regenerate = {
    description = "Regenerate the Minecraft Cities worlds after a Minecraft upgrade";
    after = [ "docker.service" "network-online.target" ];
    wants = [ "network-online.target" ];
    # Generation resumes where it stopped, so a rebuild never needs to restart it.
    # It is not a safe-reboot job either: waiting for it could hold a reboot for hours.
    restartIfChanged = false;
    unitConfig.OnFailure = "ntfy-failure@%n.service";
    path = tools;
    serviceConfig = {
      Type = "oneshot";
      WorkingDirectory = dir;
      ExecStart = "${pkgs.bash}/bin/bash ${dir}/minecraft-cities/auto-regenerate.sh";
      TimeoutStartSec = "infinity";
      Nice = 10;
    };
  };

  # After the 04:00 update has moved the server to its new image. Not Persistent:
  # a missed morning is caught by the next one.
  systemd.timers.minecraft-cities-regenerate = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*-*-* 05:00:00";
      RandomizedDelaySec = "10m";
    };
  };

  # Started by auto-regenerate.sh after installing new worlds.
  systemd.services.minecraft-cities-pregen = {
    description = "Build Distant Horizons LODs around the Minecraft Cities spawns";
    after = [ "docker.service" ];
    restartIfChanged = false;
    unitConfig.OnFailure = "ntfy-failure@%n.service";
    path = tools;
    serviceConfig = {
      Type = "oneshot";
      WorkingDirectory = dir;
      ExecStart = "${pkgs.bash}/bin/bash ${dir}/minecraft-cities/pregen-lods.sh --spots";
      # pregen-lods.sh waits through server restarts; this bounds a server that never returns.
      TimeoutStartSec = "2d";
    };
  };
}
