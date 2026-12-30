#!/bin/bash
# Install the current PiMux macOS preview from the project's main branch.
set -euo pipefail

if [[ $(uname -s) != Darwin ]]; then
    echo 'This installer requires macOS.' >&2
    exit 1
fi

if [[ $# != 0 ]]; then
    printf 'Usage: bash install-macos.sh\n'
    [[ $# == 1 && ( $1 == --help || $1 == -h ) ]] && exit 0
    exit 2
fi
brew=$(type -P brew || true)
if [[ -z $brew && -x /opt/homebrew/bin/brew ]]; then
    brew=/opt/homebrew/bin/brew
fi
if [[ -z $brew ]]; then
    echo 'Install Homebrew from https://brew.sh, then run this installer again.' >&2
    exit 1
fi

(
    stage=$(mktemp -d)
    trap 'rm -r -- "$stage"' EXIT
    git clone --quiet --depth 1 --branch main https://github.com/2-mo/pimux.git "$stage/pimux"
    printf 'Installing PiMux from commit %s\n' "$(git -C "$stage/pimux" rev-parse --short HEAD)"
    "$brew" install bash tmux ncurses python@3.14 uv
    prefix=$("$brew" --prefix)
    export PIMUX_INSTALL_PATH=$PATH
    export PATH="$prefix/opt/python@3.14/libexec/bin:$prefix/opt/ncurses/bin:$prefix/bin:$PATH"
    export PIMUX_BASH="$prefix/opt/bash/bin/bash"
    PIMUX_INSTALL_CHANNEL=main "$PIMUX_BASH" "$stage/pimux/scripts/setup-tmux.sh"
)

if [[ -t 0 && -t 1 && ${PIMUX_NO_OPEN:-0} != 1 ]]; then
    exec "$HOME/.local/bin/pimux"
fi
