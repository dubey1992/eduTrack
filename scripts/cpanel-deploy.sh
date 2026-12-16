#!/bin/bash
# Installs the backend on the cPanel host (docs/deployment.md).
#
# Run by .cpanel.yml when somebody clicks "Deploy HEAD Commit". The logic
# lives here rather than as tasks in the YAML for two reasons: cPanel's
# deployment parser is fussy about shell constructs and rejects a whole file
# silently when it dislikes one line, and a script in the repository can be
# read, reviewed and tested like any other code.
#
# **This file is public.** The repository is public on GitHub, so nothing
# here may ever be a credential. Everything secret is in backend/.env, which
# is gitignored and uploaded to the server separately.
#
# What it deliberately does NOT do: touch public_html. The Flutter web build
# is uploaded there directly, cannot be built on this host, and a deploy must
# never wipe a working site because a Dart toolchain is missing.

HOME_DIR="$(cd ~ && pwd)"
REPO="$HOME_DIR/edutrack"
LOG="$HOME_DIR/edutrack-deploy.log"
ENV_FILE="$REPO/backend/.env"
LOCK="$HOME_DIR/edutrack-deploy.lock"

# One at a time, always. This runs from cron on a host with no shell, and
# the first attempt was scheduled every minute: pip was still downloading
# over a slow link when the next run started a second install into the same
# virtualenv and truncated the log underneath it. mkdir is the lock because
# it is atomic everywhere, unlike "test -f then touch".
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "[$(date '+%H:%M:%S')] another deploy is still running - skipped" >> "$LOG"
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

# Once per commit. The deploy cron fires every minute and is meant to be
# removed as soon as the log says done, but on 2026-12-13 the host became
# unreachable and it could not be: it redeployed the same commit 1,213 times,
# each run with a fresh database backup, until the disk quota was full and
# the API answered 500 for two days (docs/schema-to-python.md, S4). A run that
# got to the end records the commit it deployed, in success or failure, and
# later runs on that commit stop here before writing anything at all.
#
# To run again on the same commit - after fixing a failed step, say - put an
# empty file named edutrack-redeploy in the home directory. It is used once.
# A pending CGI or HTTPS marker (below) also lets a run through, since that
# is somebody asking for a run on purpose.
LAST_FILE="$HOME_DIR/edutrack-deploy-last"
HEAD_COMMIT="$(git -C "$REPO" rev-parse HEAD 2>/dev/null)"

if [ -f "$HOME_DIR/edutrack-redeploy" ]; then
  rm -f "$HOME_DIR/edutrack-redeploy"
elif [ -n "$HEAD_COMMIT" ] && [ -f "$LAST_FILE" ] &&
  [ "$(head -1 "$LAST_FILE")" = "$HEAD_COMMIT" ] &&
  [ ! -f "$HOME_DIR/edutrack-install-cgi" ] && [ ! -f "$HOME_DIR/edutrack-force-https" ]; then
  exit 0
fi

# Called once a run has got to the end, whatever the result.
record_deployed_commit() {
  [ -n "$HEAD_COMMIT" ] && printf '%s\n%s\n' "$HEAD_COMMIT" "$1" > "$LAST_FILE"
}

# Counted, because the first real deploy wrote "== done ==" after every
# single step inside it had failed - migrations, Super Admin and all 59
# tables - and the only way anybody found out was reading 2,000 lines of
# log. A deploy that cannot say whether it worked is worse than one that
# fails loudly.
FAILURES=0

# Runs a step, keeps its output in the log, and remembers if it failed.
step() {
  local name="$1"
  shift
  echo "--- $name ---" >> "$LOG"

  "$@" >> "$LOG" 2>&1
  # Captured immediately. After `if cmd; then ... fi` the $? that follows
  # belongs to the if, not to cmd, and would have reported every failure
  # as "exit 0" - which is the same lie this function exists to stop.
  local status=$?

  [ "$status" -eq 0 ] && return 0

  echo "FAILED: $name (exit $status)" >> "$LOG"
  FAILURES=$((FAILURES + 1))
  return "$status"
}

# Appended, never truncated: a log that starts from nothing on every run
# cannot show what the previous run did, which is the one thing it is for.
date "+== deploy %Y-%m-%d %H:%M:%S ==" >> "$LOG"

# The app's own python, not the system one. cPanel builds the virtualenv
# under a version directory, so it is discovered rather than hardcoded - the
# host offered 3.12 where the runbook assumed 3.11, and a hardcoded path
# would have failed on a detail nobody chose.
VENV_BIN="$(ls -d "$HOME_DIR"/virtualenv/edutrack/backend-python/*/bin 2>/dev/null | head -1)"
echo "virtualenv: ${VENV_BIN:-NOT FOUND}" >> "$LOG"

# Both of these must exist first. Missing either, say so and stop: a
# half-run deploy against an unconfigured database is worse than one that
# refuses, and the log is the only place anybody will find out.
if [ -z "$VENV_BIN" ]; then
  echo "STOP: no Python app yet - create it in Setup Python App, application root edutrack/backend-python" >> "$LOG"
  exit 0
fi

if [ ! -f "$ENV_FILE" ]; then
  echo "STOP: backend/.env is missing - upload it before deploying" >> "$LOG"
  exit 0
fi

# Writable, and outside the web root: profile photos are served by an
# authenticated endpoint, never by the web server.
mkdir -p "$HOME_DIR/var/cache" "$HOME_DIR/var/media" "$HOME_DIR/backups"

# Not `pip install -r requirements.txt`: installing all forty over this
# host's link takes long enough that the process is killed every time,
# always around the compiled ones, and pip starts from the top on the next
# run with no idea it is resuming. pip_missing.py installs only what is
# missing, one package per pip call, so each run converges instead of
# repeating - and a killed run costs one package.
echo "--- pip install (only what is missing) ---" >> "$LOG"
cd "$REPO" || exit 1
"$VENV_BIN/python" scripts/pip_missing.py >> "$LOG" 2>&1
PIP_STATUS=$?

if [ "$PIP_STATUS" -ne 0 ]; then
  echo "STOP: requirements are still incomplete - the next run continues" >> "$LOG"
  exit 0
fi

cd "$REPO/backend-python" || exit 1

# The rollback for every deploy that changes the schema. Skips itself on an
# empty database, and never stops the deploy - see the command's own notes.
echo "--- backup ---" >> "$LOG"
"$VENV_BIN/python" manage.py dump_before_migrate >> "$LOG" 2>&1

# The schema belongs to the Django migrations (docs/schema-to-python.md).
# adopt_schema hands a database Laravel built over to them - once, and only
# if every column, constraint and index matches the baseline. Until it has,
# migrate must not run: it would try to create tables that already exist.
# On a database already on the Django migrations it does nothing.
if step "adopt schema" "$VENV_BIN/python" manage.py adopt_schema; then
  step "migrate" "$VENV_BIN/python" manage.py migrate school --noinput
else
  echo "SKIPPED: migrate - the schema was not adopted (see above)" >> "$LOG"
fi

# Safe to run again: an account that already exists is left untouched, so a
# password its owner has since changed is never reset back.
step "super admin" "$VENV_BIN/python" manage.py create_super_admin

# Every model must still describe its table.
step "check_models" "$VENV_BIN/python" manage.py check_models

# The public website is plain HTML the server writes (docs/seo.md, S2). A
# deploy can change its templates, styles or .htaccess, so it is rewritten
# here as well as on every publish. Skipped, not failed, where the web root
# has not been configured.
step "public website" "$VENV_BIN/python" manage.py build_public_site --if-configured

# Passenger reloads when this is touched; without it the old code keeps
# serving and a successful deploy looks like it did nothing.
echo "--- restart ---" >> "$LOG"
mkdir -p "$REPO/backend-python/tmp"
touch "$REPO/backend-python/tmp/restart.txt"

# Does the application actually answer? A deploy that installs cleanly and
# leaves a dead site is the failure mode this whole file has been chasing,
# and the web server's 404 cannot tell "app is broken" from "app is never
# called". This calls the WSGI object directly, so the log says which.
cd "$REPO" || exit 1
step "self check" "$VENV_BIN/python" scripts/check_wsgi.py

# Switching the API to CGI is asked for by a marker file, not by a flag in
# this script: a marker is a thing somebody puts there on purpose, once,
# through the file manager - and it is consumed here, so the rewrite of a
# live .htaccess cannot happen twice by accident. The installer has its own
# self-test and refuses to touch .htaccess until the CGI script answers 200.
if [ -f "$HOME_DIR/edutrack-install-cgi" ] && [ ! -f "$HOME_DIR/edutrack-cgi-installed" ]; then
  rm -f "$HOME_DIR/edutrack-install-cgi"
  step "install cgi fallback" /bin/bash "$REPO/scripts/install-cgi-fallback.sh"
fi

# Same shape as the CGI switch: a marker put there on purpose, consumed
# here, and a script that checks its own work and rolls itself back.
if [ -f "$HOME_DIR/edutrack-force-https" ] && [ ! -f "$HOME_DIR/edutrack-https-forced" ]; then
  rm -f "$HOME_DIR/edutrack-force-https"
  step "force https on the portal" /bin/bash "$REPO/scripts/force-https.sh"
fi

if [ "$FAILURES" -eq 0 ]; then
  echo "== done ==" >> "$LOG"
  # A marker that says the install finished, so a repeating cron can be
  # told to leave it alone without anybody reading the log.
  touch "$HOME_DIR/edutrack-deployed"
  record_deployed_commit "done"
else
  echo "== done, WITH $FAILURES FAILED STEP(S) - search the log for FAILED ==" >> "$LOG"
  echo "Not retried on this commit: fix the cause, then create ~/edutrack-redeploy or push a new commit." >> "$LOG"
  rm -f "$HOME_DIR/edutrack-deployed"
  record_deployed_commit "failed"
  exit 1
fi
