# Recolour the current Ghostty tab or split to match the host being SSHed into,
# then restore it on exit. Themes live in ~/.config/ghostty/themes/<host>.

_ghibli_apply_theme() {
  local line key val
  while IFS= read -r line; do
    key=${line%% = *} val=${line#* = }
    case ${key} in
      palette)      printf '\e]4;%s\e\\' "${val/=/;}" ;;
      foreground)   printf '\e]10;%s\e\\' "${val}" ;;
      background)   printf '\e]11;%s\e\\' "${val}" ;;
      cursor-color) printf '\e]12;%s\e\\' "${val}" ;;
    esac
  done < "$1"
}

_ghibli_restore_theme() {
  local own=~/.config/ghostty/themes/${${HOST%%.*}:l}
  # Inside an SSH session, a plain reset would show the client's colours.
  if [[ -n ${SSH_TTY} && -r ${own} ]]; then
    _ghibli_apply_theme "${own}"
  else
    printf '\e]104\e\\\e]110\e\\\e]111\e\\\e]112\e\\'
  fi
}

# Prints the theme name for the given ssh arguments, or nothing.
_ghibli_ssh_theme() {
  local key val
  command ssh -G "$@" 2>/dev/null | while read -r key val; do
    [[ ${key} == (host|hostname) ]] || continue
    case ${val:l} in
      calcifer|calcifer.*|homeserver|homeserver.*|192.168.50.100|100.104.46.115) print calcifer; return ;;
      no-face|no-face.*|100.94.21.37) print no-face; return ;;
      totoro|totoro.*|192.168.50.180|100.113.62.81) print totoro; return ;;
      jiji|jiji.*|100.105.146.77) print jiji; return ;;
    esac
  done
}

ssh() {
  local theme file
  if [[ -t 0 && -t 1 && ( ${TERM_PROGRAM} == ghostty || ${TERM} == xterm-ghostty ) ]]; then
    theme=$(_ghibli_ssh_theme "$@")
  fi
  file=~/.config/ghostty/themes/${theme}
  if [[ -z ${theme} || ! -r ${file} ]]; then
    command ssh "$@"
    return
  fi
  {
    _ghibli_apply_theme "${file}"
    command ssh "$@"
  } always {
    _ghibli_restore_theme
  }
}
