# Root module of the homeserver NixOS configuration, built by ./flake.nix.
# Each concern lives in ./modules; values shared between modules live in
# ./lib/shared.nix; Home Manager user configs live in ./home.
# Options: https://search.nixos.org/options and configuration.nix(5).

{ ... }:

{
  imports = [
    ./hardware-configuration.nix
    ./modules/base.nix
    ./modules/networking.nix
    ./modules/tailscale.nix
    ./modules/storage.nix
    ./modules/users.nix
    ./modules/shell.nix
    ./modules/home-manager.nix
    ./modules/compat.nix
    ./modules/ssh.nix
    ./modules/forgejo-runner.nix
    ./modules/docker.nix
    ./modules/mirklurk.nix
    ./modules/auto-upgrade.nix
    ./modules/reboot-reminder.nix
    ./modules/safe-reboot.nix
    ./modules/plex-album-check.nix
    ./modules/minecraft-cities.nix
    ./modules/ntfy.nix
    ./modules/backups.nix
    ./modules/nvidia.nix
    ./modules/server-atlas.nix
    ./modules/wake-web.nix
    ./modules/attacks.nix
  ];

  # This option defines the first version of NixOS you have installed on this particular machine,
  # and is used to maintain compatibility with application data (e.g. databases) created on older NixOS versions.
  #
  # Most users should NEVER change this value after the initial install, for any reason,
  # even if you've upgraded your system to a new NixOS release.
  #
  # This value does NOT affect the Nixpkgs version your packages and OS are pulled from,
  # so changing it will NOT upgrade your system - see https://nixos.org/manual/nixos/stable/#sec-upgrading for how
  # to actually do that.
  #
  # This value being lower than the current NixOS release does NOT mean your system is
  # out of date, out of support, or vulnerable.
  #
  # Do NOT change this value unless you have manually inspected all the changes it would make to your configuration,
  # and migrated your data accordingly.
  #
  # For more information, see `man configuration.nix` or https://nixos.org/manual/nixos/stable/options#opt-system.stateVersion .
  system.stateVersion = "25.11"; # Did you read the comment?
}
