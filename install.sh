#!/usr/bin/env bash
# Install the latest Linux release or opt into the main branch.
set -euo pipefail
[[ $(uname -s) == Linux ]] || {
    printf 'This download installer supports Linux. For the macOS source preview, use a reviewed checkout and scripts/setup-tmux.sh; see docs/macos.md.\n' >&2
    exit 1
}
if [[ $# == 1 && $1 == --main ]]; then
    command -v git >/dev/null || { printf 'The main branch installer requires git.\n' >&2; exit 1; }
    install_work=$(mktemp -d)
    trap 'rm -rf -- "$install_work"' EXIT
    git clone --quiet --depth 1 --branch main https://github.com/2-mo/pimux.git "$install_work/pimux"
    printf 'Installing PiMux from main at %s\n' "$(git -C "$install_work/pimux" rev-parse --short HEAD)"
    PIMUX_INSTALL_CHANNEL=main bash "$install_work/pimux/scripts/setup-tmux.sh"
    exit
fi
if [[ $# != 0 ]]; then
    printf 'Usage: bash install.sh [--main]\n'
    [[ $# == 1 && ( $1 == --help || $1 == -h ) ]] && exit 0
    exit 2
fi
for dependency in curl tar sha256sum; do
    command -v "$dependency" >/dev/null 2>&1 || {
        printf 'PiMux installer requires %s.\n' "$dependency" >&2
        exit 1
    }
done
release_url=https://github.com/2-mo/pimux/releases/latest/download
install_work=$(mktemp -d)
trap 'rm -rf -- "$install_work"' EXIT
curl --fail --show-error --silent --location --proto '=https' --tlsv1.2 \
    "$release_url/pimux-linux.tar.gz" -o "$install_work/pimux-linux.tar.gz"
curl --fail --show-error --silent --location --proto '=https' --tlsv1.2 \
    "$release_url/SHA256SUMS" -o "$install_work/SHA256SUMS"
(cd "$install_work" && sha256sum --check SHA256SUMS)
tar --extract --gzip --no-same-owner --file "$install_work/pimux-linux.tar.gz" --directory "$install_work"
installer="$install_work/pimux/scripts/setup-tmux.sh"
# Keep installation working while the latest release still has the previous layout.
[[ -f $installer ]] || installer="$install_work/pimux/setup-tmux.sh"
PIMUX_INSTALL_CHANNEL=release bash "$installer"
