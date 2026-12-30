#!/bin/bash
# Server step of coordinator inbox-agent install.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
base=.local/state/sreestack-inbox
binary=${1:-../bin/coordinator-native}
ssh_opts=(-oBatchMode=yes -oConnectTimeout=6)
dns=$(cat "$HOME/.config/sreestack/inbox-host")
label='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
[[ $dns =~ ^$label\.$label\.ts\.net$ ]] || { echo "Expected a private Tailscale DNS name" >&2; exit 1; }
url=https://$dns:10443
peer=${dns%%.*}
status=$(tailscale status --json)
login=$(jq -er '.User[.Self.UserID|tostring].LoginName | strings' <<< "$status")
self=$(jq -r '(.Self.DNSName // "") | rtrimstr(".")' <<< "$status")
[[ $login =~ ^[a-zA-Z0-9._+@-]+$ ]]
on_peer() {
  if [[ $self == "$dns" ]]; then (cd && bash -c "$*"); else ssh "${ssh_opts[@]}" "$peer" "$@"; fi
}
target=$(on_peer tailscale status --json | jq -er '.Self.DNSName | rtrimstr(".")')
[[ $target == "$dns" ]] || { echo "SSH destination does not match configured inbox" >&2; exit 1; }
on_peer tailscale serve status --json | jq -e --arg host "$dns:10443" '
  if .AllowFunnel[$host] then error("Public route refused")
  elif ((.TCP // {}) | has("10443")) and .Web[$host].Handlers != {"/": {"Proxy": "http://127.0.0.1:18437"}}
  then error("10443 already in use") else true end' >/dev/null
[[ -f $binary ]] || { echo "Supply a native Linux server binary" >&2; exit 1; }
stage=$(on_peer "umask 077; command -v sqlite3 >/dev/null && mkdir -p $base/media && mktemp -d $base/release.XXXXXXXX")
[[ $stage =~ ^\.local/state/sreestack-inbox/release\.[a-zA-Z0-9]+$ ]]
assets=(inbox.html components.html inbox.css components.js inbox.js gallery.js type)
if [[ $self == "$dns" ]]; then
  cp "$binary" "$HOME/$stage/coordinator"
  cp -r "${assets[@]}" "$HOME/$stage/"
else
  scp "${ssh_opts[@]}" "$binary" "$peer:$stage/coordinator"
  scp "${ssh_opts[@]}" -r "${assets[@]}" "$peer:$stage/"
fi
rollback() {
  on_peer bash -s -- "$stage" <<'RESTORE'
set -eu
unit=$HOME/.config/systemd/user/sreestack-inbox.service
if test -f "$1/previous.service"; then
  cp "$1/previous.service" "$unit"
  systemctl --user daemon-reload
  systemctl --user restart sreestack-inbox
  systemctl --user is-active --quiet sreestack-inbox
elif test -f "$1/first-install"; then
  systemctl --user disable --now sreestack-inbox
  rm -f "$unit"
  systemctl --user daemon-reload
fi
RESTORE
}
trap 'rollback || echo "Could not verify inbox recovery" >&2' EXIT
on_peer bash -s -- "$login" "$dns" "$stage" <<'REMOTE'
set -eu
umask 077
chmod 700 "$3/coordinator"
"$3/coordinator" --help >/dev/null
unit=$HOME/.config/systemd/user/sreestack-inbox.service
mkdir -p ~/.config/systemd/user
if test -f "$unit"; then cp "$unit" "$3/previous.service"; else touch "$3/first-install"; fi
cat > "$unit" <<UNIT
[Unit]
Description=SreeStack private coordinator inbox
[Service]
WorkingDirectory=%h/$3
Environment=COORDINATOR_ROOT=%h/$3
ExecStart=%h/$3/coordinator inbox serve
Environment=INBOX_LOGIN=$1
Environment=INBOX_DNS=$2
Restart=on-failure
NoNewPrivileges=yes
UMask=0077
[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable sreestack-inbox
systemctl --user restart sreestack-inbox
sleep 1
systemctl --user is-active --quiet sreestack-inbox
tailscale serve --bg --https=10443 http://127.0.0.1:18437
loginctl show-user "$(id -un)" -p Linger
REMOTE
curl -fsS --max-time 15 "$url/board" >/dev/null
on_peer bash -s -- "$stage" <<'ACTIVATE'
set -eu
ln -s "${1##*/}/coordinator" "$1/new-inbox"
mv -Tf "$1/new-inbox" .local/state/sreestack-inbox/coordinator
ACTIVATE
trap - EXIT
