#!/bin/bash
# Travel (job travel_reminders): sends again the mails that failed, and closes requests without an answer. Nobody is reminded of
# anything by mail. By day only. Install as:
#
#*/30 7-21 * * * bash /srv/Shelter/deploy/TRAVEL_REMINDERS.sh
#
# A mail about something a person did goes at once, without this job, and is sent again also while the scheduled
# emails are off. Only the mail "closed without an answer" asks Admin -> Email purposes -> "All scheduled emails" first; requests
# are closed also while that is off.

set -e

PROJECT_DIR="/srv/Shelter"
VENV_DIR="$PROJECT_DIR/ENV3"

export VIRTUAL_ENV="$VENV_DIR"
export PATH="$VENV_DIR/bin:$PATH"
export DJANGO_SETTINGS_MODULE=shelter.settings

cd "$PROJECT_DIR"

LOG_DIR="$HOME/sync_logs"
LOG_FILE="$LOG_DIR/travel_reminders.log"
MAX_SIZE=$((2 * 1024 * 1024))
mkdir -p "$LOG_DIR"

if [ -f "$LOG_FILE" ]; then
	CURRENT_SIZE=$(stat -c%s "$LOG_FILE" 2>/dev/null || echo 0)
	if [ "$CURRENT_SIZE" -ge "$MAX_SIZE" ]; then
		mv "$LOG_FILE" "${LOG_FILE}.1"
		touch "$LOG_FILE"
	fi
else
	touch "$LOG_FILE"
fi

exec >>"$LOG_FILE" 2>&1

trap 'echo "[ERROR] $(date "+%Y-%m-%d %H:%M:%S") - FAILED at line $LINENO running: $BASH_COMMAND"' ERR

echo "========== $(date "+%Y-%m-%d %H:%M:%S") : travel job starting =========="
"$VENV_DIR/bin/python" manage.py run_job travel_reminders --trigger cron
echo "========== $(date "+%Y-%m-%d %H:%M:%S") : travel job finished =========="
