#!/usr/bin/env bash
# R11 · On rustfs-1, once the cluster says `Disks: 3 (3 online)`: the two buckets, versioning on
# the backups, and one user per program with only its policy. admin is never in a .env.
#
#   APP_SECRET=… BACKUP_SECRET=… bash deploy/isard/rustfs.sh      # rc alias `cluster` set first
set -euo pipefail
: "${APP_SECRET:?}" "${BACKUP_SECRET:?}"
HERE=$(cd "$(dirname "$0")" && pwd)

rc admin info cluster cluster | sed -n "/Servers/,/EC Parity/p"

# The buckets: private (no anonymous policy on either). Versions on the backups, so an overwritten
# or deleted copy can still be recovered.
rc mb cluster/ecb-reports
rc mb cluster/ecb-backup
rc version enable cluster/ecb-backup

# One user per program, each with only its policy: the server reads and writes reports; the
# backup lists, reads and writes copies. Neither can touch the other's bucket.
rc admin policy create cluster/ ecb-app "$HERE/policy-app.json"
rc admin policy create cluster/ ecb-backup "$HERE/policy-backup.json"
rc admin user add cluster/ ecb-app "$APP_SECRET"
rc admin user add cluster/ ecb-backup "$BACKUP_SECRET"
rc admin policy attach cluster/ ecb-app --user ecb-app
rc admin policy attach cluster/ ecb-backup --user ecb-backup
rc admin user info cluster/ ecb-app
rc admin user info cluster/ ecb-backup
