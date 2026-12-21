# Boot, kernel hardening, Nix settings, locale and privilege escalation.
{ pkgs, ... }:

{
  # Boot
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  boot.loader.systemd-boot.configurationLimit = 5;

  # Use default kernel (follows NixOS channel).
  # If NVIDIA breaks on a kernel update, temporarily pin to the previous LTS:
  #   boot.kernelPackages = pkgs.linuxPackages_6_12;
  # Check NVIDIA compatibility at: https://www.nvidia.com/en-us/drivers/unix/

  # Kernel hardening (CIS / KSPP recommendations)
  boot.kernel.sysctl = {
    "kernel.sysrq" = 0;                     # Disable Magic SysRq key (no physical keyboard on headless server)
    "kernel.kptr_restrict" = 2;              # Hide kernel pointers from all users (hardens KASLR)
    "kernel.dmesg_restrict" = 1;             # Restrict dmesg to CAP_SYSLOG
    "kernel.yama.ptrace_scope" = 2;          # Restrict ptrace to CAP_SYS_PTRACE
    "net.core.bpf_jit_harden" = 2;          # Harden BPF JIT compiler
    "kernel.unprivileged_bpf_disabled" = 1;  # Disable unprivileged BPF
  };

  # Never load kernel SCTP. Nothing here uses it (WebRTC data channels run
  # SCTP in userspace over UDP), yet any container can make the host autoload
  # it with one socket() call. NGINX2Root (November 2026) used an unpatched
  # SCTP bug to turn nginx code execution into host root. Unlike `blacklist`,
  # `install` also refuses explicit loads.
  boot.extraModprobeConfig = ''
    install sctp ${pkgs.coreutils}/bin/false
  '';

  # Unfree + NVIDIA EULA
  nixpkgs.config.allowUnfree = true;
  nixpkgs.config.nvidia.acceptLicense = true;

  # Time / locale / console
  time.timeZone = "America/Chicago";
  i18n.defaultLocale = "en_US.UTF-8";
  console = {
    font = "Lat2-Terminus16";
    keyMap = "us";
  };

  # Flakes
  nix.settings.experimental-features = [ "nix-command" "flakes" ];

  # The daily auto-upgrade adds a generation most days and nothing removed
  # them. Keep a month of rollback targets; the running and booted systems are
  # GC roots regardless of age. Monday morning is clear of the nightly
  # backup/update window and Sunday's scrub and weekly offsite sync.
  nix.gc = {
    automatic = true;
    dates = "Mon *-*-* 05:15:00";
    options = "--delete-older-than 30d";
  };
  nix.optimise = {
    automatic = true;
    dates = [ "Mon *-*-* 06:00:00" ];
  };

  # sudo-rs — memory-safe Rust sudo with credential caching + asterisk feedback
  security = {
    sudo-rs = {
      enable = true;
      extraConfig = ''
        @includedir /etc/sudoers.d
      '';
      extraRules = [{
        groups = [ "wheel" ];
        commands = [{
          command = "ALL";
          options = [ "SETENV" ];  # allow `sudo -E` to preserve env (like doas keepEnv)
        }];
      }];
    };
    sudo.enable = false;
  };

  environment.etc."sudoers.d/mirklurk-snapshot" = {
    # Exact-command unattended trigger only; no other units/verbs are allowed.
    text = "danteb ALL=(root) NOPASSWD: /run/current-system/sw/bin/systemctl start mirklurk-snapshot.service\n";
    mode = "0440";
    user = "root";
    group = "root";
  };
}
