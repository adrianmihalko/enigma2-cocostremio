#!/bin/sh
# Build CocoStremio, install it on a receiver and restart its GUI.
# Usage: ./deploy.sh ADDRESS      Extra ssh options can be given in SSH_OPTS.
set -eu
[ $# -eq 1 ] || { echo "Usage: $0 ADDRESS" >&2; exit 2; }
box=$1
cd "$(dirname "$0")"
run() { ssh ${SSH_OPTS:-} "root@$box" "$1"; }

package=$(python3 build.py)
remote=/tmp/$(basename "$package")
run "cat > $remote" < "$package"
run "opkg install --force-reinstall $remote; result=\$?; rm -f $remote; exit \$result"

# A restart would cut off a running recording.
if ! run "wget -qO- http://127.0.0.1/api/statusinfo" | grep -q '"isRecording": "false"'; then
	echo "Installed, but NOT restarted: the receiver is recording or its state is unknown."
	exit 3
fi
run "init 4; sleep 4; init 3"
for try in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
	sleep 3
	if run "wget -qO- http://127.0.0.1/api/statusinfo 2>/dev/null" | grep -q inStandby; then
		echo "Installed and restarted."
		exit 0
	fi
done
echo "Installed, but the GUI did not come back within 45 seconds." >&2
exit 1
