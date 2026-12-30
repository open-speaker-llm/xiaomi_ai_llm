#!/bin/sh
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
exec python3 -I -B provision_mail.py
