#!/bin/sh
# Reproduce only the published trial. Current route sources target newer builds.
set -eu
[ "$#" = 2 ] || { echo 'usage: build_trial.sh XZ_5_8_4_TAR_GZ NEW_DIRECTORY' >&2; exit 2; }
unset CDPATH
root=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
release=7be95417cca73d87ae422d76b855febcdcbb95b9
git -C "$root" cat-file -e "$release^{commit}" 2>/dev/null || {
    echo "Missing trial.1 source. See tools/lx06-route/README.md." >&2
    exit 1
}
stage=$(mktemp -d "${TMPDIR:-/tmp}/lx06-trial.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
git -C "$root" archive "$release" LICENSE device tools/lx06-route > "$stage/source.tar"
tar -xf "$stage/source.tar" -C "$stage"
sh "$stage/tools/lx06-route/build_trial.sh" "$@"
