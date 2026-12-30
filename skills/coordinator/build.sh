#!/bin/sh
set -eu
cd "$(dirname "$0")"
root=$(pwd -P)
mkdir -p bin
stage=$(mktemp -d "$root/bin/.build.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
cd src
blood build --release -o "$stage/coordinator-native"
"$stage/coordinator-native" --help >/dev/null
cat >"$stage/coordinator" <<'LAUNCH'
#!/bin/sh
set -eu
COORDINATOR_ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
export COORDINATOR_ROOT
if [ -n "$(find "$COORDINATOR_ROOT/src" -name '*.blood' -newer "$COORDINATOR_ROOT/bin/coordinator-native" -print -quit)" ]; then
    echo "Coordinator sources changed. Run $COORDINATOR_ROOT/build.sh" >&2
    exit 1
fi
exec "$COORDINATOR_ROOT/bin/coordinator-native" "$@"
LAUNCH
chmod 755 "$stage/coordinator"
mv -f "$stage/coordinator-native" "$root/bin/"
mv -f "$stage/coordinator" "$root/bin/"
