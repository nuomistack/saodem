#!/bin/sh
# Download, verify, and install a standalone macOS release.

main() (
  set -eu
  repository=https://github.com/nuomistack/saodem
  case $(uname -s) in
    Darwin) ;;
    *) echo 'Standalone installation supports macOS here; use bootstrap.ps1 on Windows.' >&2; exit 1 ;;
  esac
  architecture=$(uname -m)
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then
    architecture=arm64
  fi
  case $architecture in
    arm64|x86_64) ;;
    *) echo "Unsupported architecture: $architecture" >&2; exit 1 ;;
  esac
  for tool in curl tar shasum mktemp; do
    command -v "$tool" >/dev/null 2>&1 || { echo "Required system tool: $tool" >&2; exit 1; }
  done
  version=${SAODEM_VERSION:-latest}
  if [ "$version" = latest ]; then
    release=$(curl -fsSL --retry 2 --connect-timeout 15 --max-time 120 -o /dev/null -w '%{url_effective}' "$repository/releases/latest") || {
      echo 'No published release is available, or GitHub could not be reached.' >&2; exit 1;
    }
    case $release in
      "$repository/releases/tag/"*) version=${release##*/} ;;
      *) echo 'GitHub did not return a release tag.' >&2; exit 1 ;;
    esac
  fi
  case $version in
    v[0-9]*) ;;
    *) echo 'SAODEM_VERSION must be a version tag such as v0.4.1.' >&2; exit 1 ;;
  esac
  case $version in *[!a-zA-Z0-9._-]*) echo 'Invalid release tag.' >&2; exit 1 ;; esac
  asset=saodem-macos-$architecture.tar.gz
  temporary=$(mktemp -d "${TMPDIR:-/tmp}/saodem-download.XXXXXX")
  trap 'rm -rf "$temporary"' 0
  trap 'exit 1' HUP INT TERM
  cd "$temporary"
  echo "Downloading Saodem $version ($architecture)…"
  for file in "$asset" "$asset.sha256"; do
    curl -fL --retry 2 --connect-timeout 15 --max-time 600 -o "$file" "$repository/releases/download/$version/$file" || {
      echo "Could not download $file for $version." >&2; exit 1;
    }
  done
  echo 'Verifying SHA256...'
  read -r expected filename < "$asset.sha256"
  case $expected in *[!a-fA-F0-9]*) echo 'Invalid SHA256 file.' >&2; exit 1 ;; esac
  if [ "${#expected}" -ne 64 ] || [ "$filename" != "$asset" ]; then
    echo 'Invalid SHA256 file.' >&2; exit 1
  fi
  actual=$(shasum -a 256 "$asset")
  if [ "${actual%% *}" != "$expected" ]; then
    echo 'SHA256 mismatch; installation was stopped.' >&2; exit 1
  fi
  echo 'Extracting release...'
  tar -xzf "$asset"
  if [ ! -x saodem/saodem ]; then
    echo 'The release does not contain the Saodem executable.' >&2; exit 1
  fi
  echo 'Installing Saodem...'
  ./saodem/saodem --install "$@"
)

main "$@"
