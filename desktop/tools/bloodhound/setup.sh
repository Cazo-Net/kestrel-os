#!/bin/sh
# Runs as root before each start of bloodhound.service: create the database the first
# time, and choose a random password for the first login.
set -e
as_postgres() { runuser -u postgres -- "$@"; }
until as_postgres psql -qAtc 'SELECT 1' >/dev/null 2>&1; do sleep 1; done
[ "$(as_postgres psql -Atc "SELECT 1 FROM pg_roles WHERE rolname = 'bloodhound'")" = 1 ] ||
	as_postgres createuser bloodhound
[ "$(as_postgres psql -Atc "SELECT 1 FROM pg_database WHERE datname = 'bloodhound'")" = 1 ] ||
	as_postgres createdb --owner bloodhound bloodhound
if [ ! -f /var/lib/bloodhound/first-login ]; then
	umask 077
	echo "bhe_default_admin_password=$(openssl rand -base64 18)" > /var/lib/bloodhound/first-login
fi
