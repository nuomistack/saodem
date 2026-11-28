#!/bin/sh
# Install a local standalone bundle or source checkout.
set -e
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
if [ -x "$SCRIPT_DIR/saodem" ]; then
  case "$1" in
    --uninstall|--status) exec "$SCRIPT_DIR/saodem" "$@" ;;
    *) exec "$SCRIPT_DIR/saodem" --install "$@" ;;
  esac
fi
if [ ! -f "$SCRIPT_DIR/install.py" ]; then
  echo "Extract the complete release bundle, or run this script from a source checkout." >&2
  exit 1
fi
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    exec "$candidate" "$SCRIPT_DIR/install.py" "$@"
  fi
done
echo "Source installation requires Python 3.8+. Download a standalone release to install without additional runtimes." >&2
exit 1
