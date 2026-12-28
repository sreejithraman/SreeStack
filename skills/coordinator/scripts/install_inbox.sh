#!/bin/bash
# Server step of inbox_agent.py install.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
base=.local/state/sreestack-inbox
ssh_opts=(-oBatchMode=yes -oConnectTimeout=6)
url=$(python3 inbox.py url)
dns=${url#https://}
dns=${dns%:10443}
peer=${dns%%.*}
status=$(tailscale status --json)
login=$(python3 -c 'import json,sys; s=json.load(sys.stdin); print(s["User"][str(s["Self"]["UserID"])]["LoginName"])' <<< "$status")
self=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"].get("DNSName", "").rstrip("."))' <<< "$status")
[[ $login =~ ^[a-zA-Z0-9._+@-]+$ ]]
# On the inbox host itself, run each step in $HOME as SSH would.
on_peer() {
  if [[ $self == "$dns" ]]; then (cd && bash -c "$*"); else ssh "${ssh_opts[@]}" "$peer" "$@"; fi
}
on_peer tailscale status --json | python3 -c '
import json, sys
if json.load(sys.stdin)["Self"]["DNSName"].rstrip(".") != sys.argv[1]:
    sys.exit("SSH destination does not match configured inbox")
' "$dns"
on_peer python3 - "$dns" <<'PY'
import json, subprocess, sys
host = sys.argv[1] + ":10443"
config = json.loads(subprocess.check_output(["tailscale","serve","status","--json"])) or {}
if "10443" in (config.get("TCP") or {}):
    handlers = (config.get("Web") or {}).get(host, {}).get("Handlers", {})
    if handlers != {"/": {"Proxy": "http://127.0.0.1:18437"}}:
        raise SystemExit("10443 already in use")
if (config.get("AllowFunnel") or {}).get(host):
    raise SystemExit("Public route refused")
PY
stage=$(on_peer "umask 077; mkdir -p $base/media && mktemp -d $base/release.XXXXXXXX")
[[ $stage =~ ^\.local/state/sreestack-inbox/release\.[a-zA-Z0-9]+$ ]]
read -r -a web_files <<< "$(python3 -c 'import inbox; print(*inbox.WEB_FILES)')"
if [[ $self == "$dns" ]]; then
  cp -r inbox.py "${web_files[@]}" type ~/"$stage/"
else
  scp "${ssh_opts[@]}" -r inbox.py "${web_files[@]}" type "$peer:$stage/"
fi
rollback() {
  on_peer bash -s -- "$stage" <<'RESTORE'
set -eu
if test -f "$1/previous.service"; then
  cp "$1/previous.service" ~/.config/systemd/user/sreestack-inbox.service
  systemctl --user daemon-reload
  systemctl --user restart sreestack-inbox
  systemctl --user is-active --quiet sreestack-inbox
fi
RESTORE
}
trap 'rollback || echo "Could not verify inbox recovery" >&2' EXIT
on_peer bash -s -- "$login" "$dns" "$stage" <<'REMOTE'
set -eu
umask 077
python3 -m py_compile "$3/inbox.py"
unit=$HOME/.config/systemd/user/sreestack-inbox.service
mkdir -p ~/.config/systemd/user
if test -f "$unit"; then cp "$unit" "$3/previous.service"; fi
cat > "$unit" <<UNIT
[Unit]
Description=SreeStack private coordinator inbox
[Service]
ExecStart=/usr/bin/python3 %h/$3/inbox.py serve
Environment=INBOX_LOGIN=$1
Environment=INBOX_DNS=$2
Restart=on-failure
NoNewPrivileges=yes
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
on_peer python3 - "$stage" <<'PY'
from pathlib import Path
import sys
stage = Path(sys.argv[1])
link = stage / "new-inbox"
link.symlink_to(stage.name + "/inbox.py")
link.replace(stage.parent / "inbox.py")
PY
trap - EXIT
