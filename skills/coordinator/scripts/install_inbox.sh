#!/bin/bash
# Install from the Mac that owns the T3 records. Re-run to deploy a new version.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
base=.local/state/sreestack-inbox
ssh_opts=(-oBatchMode=yes -oConnectTimeout=6)
url=$(python3 inbox.py url)
dns=${url#https://}
dns=${dns%:10443}
peer=${dns%%.*}
login=$(tailscale status --json | python3 -c 'import json,sys; s=json.load(sys.stdin); print(s["User"][str(s["Self"]["UserID"])]["LoginName"])')
[[ $login =~ ^[a-zA-Z0-9._+@-]+$ ]]
ssh "${ssh_opts[@]}" "$peer" tailscale status --json | python3 -c '
import json, sys
if json.load(sys.stdin)["Self"]["DNSName"].rstrip(".") != sys.argv[1]:
    sys.exit("SSH destination does not match configured inbox")
' "$dns"
ssh "${ssh_opts[@]}" "$peer" python3 - "$dns" <<'PY'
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
stage=$(ssh "${ssh_opts[@]}" "$peer" "umask 077; mkdir -p $base/media && mktemp -d $base/release.XXXXXXXX")
[[ $stage =~ ^\.local/state/sreestack-inbox/release\.[a-zA-Z0-9]+$ ]]
read -r -a web_files <<< "$(python3 -c 'import inbox; print(*inbox.WEB_FILES)')"
scp "${ssh_opts[@]}" -r inbox.py "${web_files[@]}" type "$peer:$stage/"
ssh "${ssh_opts[@]}" "$peer" bash -s -- "$login" "$dns" "$stage" <<'REMOTE'
set -eu
umask 077
python3 -m py_compile "$3/inbox.py"
cd ~/.local/state/sreestack-inbox
ln -s "${3##*/}" "${3##*/}-link"
mv -Tf "${3##*/}-link" current
ln -sfn current/inbox.py inbox.py
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/sreestack-inbox.service <<UNIT
[Unit]
Description=SreeStack private coordinator inbox
[Service]
ExecStart=/usr/bin/python3 %h/.local/state/sreestack-inbox/current/inbox.py serve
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
loginctl show-user "$USER" -p Linger
REMOTE
curl -fsS --max-time 15 "$url/board" >/dev/null
