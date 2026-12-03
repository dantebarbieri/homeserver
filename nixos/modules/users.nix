# Login accounts.
{ pkgs, lib, inputs, ... }:

let
  # Forced command for No-Face's wake-web key: prints `<secs since boot>
  # <secs since waking> boot|resume`. It must match wake's Linux uptime probe
  # (LINUX_UPTIME in src/presets.rs, wake v0.4.0); update it when wake does.
  # Reading resumes from the kernel journal relies on danteb being in wheel.
  wakeUptimeProbe = pkgs.writeShellScript "wake-uptime-probe" ''
    PATH=${lib.makeBinPath [ pkgs.coreutils pkgs.systemd ]}
    up=$(cut -d. -f1 /proc/uptime); now=$(date +%s)
    r=$(journalctl -q -k -b -o short-unix --no-pager -g 'PM: (suspend|hibernation: hibernation) exit' 2>/dev/null | tail -n 1 | cut -d. -f1)
    n=$(cat /sys/power/suspend_stats/success 2>/dev/null)
    if [ -n "$r" ]; then echo "$up $((now - r)) resume"
    elif [ "''${n:-0}" = 0 ]; then echo "$up $up boot"
    else echo "$up"; fi
  '';
in
{
  # User
  users = {
    defaultUserShell = pkgs.zsh;
    users.danteb = {
      isNormalUser = true;
      linger = true;
      extraGroups = [ "docker" "wheel" ];
      openssh.authorizedKeys.keys = [
        "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBH5PB799wDZ5lqHUn0HDnEudAaUk9ihMYk2/vE7O8ZZ+ykEEycFa1BFxVP4EnIe9J9jyD9GVYs2vgngMNFEmeAE=" # Dante's iPhone (Termius)
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGSElIxTg8VbjbB3O2WVMvZJYfP4GBzg5uzJSaKKu12f dantevbarbieri@gmail.com" # Dante's MacBook Pro
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPdijU1XLbXrh1yMq7RtrLrIaTtWibnMAFcxTfFm1Y+g dantevbarbieri@gmail.com" # Dante's Windows PC (Totoro)
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIC+RoHi5LOQGjERpsKhtgCkKzbm60ccYf1OzJKmin5B3 Dante@DESKTOP-13QOG4J homeserver 2026-07" # Dante's Windows PC (DESKTOP-13QOG4J)
        "from=\"192.168.50.0/24\" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICyal4lyCBCbL5DzWd85KyppesDEXfQZWO8sLeOjc2Dc dantebarbieri@no-face" # Mac Studio "No-Face" (LAN only)
        "command=\"${wakeUptimeProbe}\",restrict,from=\"192.168.50.80\" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHgMiFN6fmLdUqJ6nAX8vO9scAnHtV7Qh+ZmE2FF36Ma wake-web@no-face" # wake-web fallback on No-Face: uptime only (docker/docs/WAKE-WEB.md)
      ];
      packages = with pkgs; [
        tree
        inputs.wake.packages.${pkgs.stdenv.hostPlatform.system}.default
      ];
    };
    groups.studio-tunnel = { };
    users.studio-tunnel = {
      isSystemUser = true;
      group = "studio-tunnel";
      home = "/var/lib/studio-tunnel";
      createHome = true;
      shell = "${pkgs.shadow}/bin/nologin";
    };
  };

  # A nondefault path makes authentication fail closed without the SSH Match block.
  environment.etc."ssh/studio-transfer-keys" = {
    # StrictModes rejects a symlink through the group-writable /nix/store.
    mode = "0444";
    text = ''
      from="192.168.50.80",restrict,port-forwarding,permitopen="127.0.0.1:1445",permitopen="127.0.0.1:8266" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFKbRYiXxVFT4I9lfLIGxE93cYhs55ZulgeT8FdkI6BB studio-transfer@no-face
    '';
  };
}
