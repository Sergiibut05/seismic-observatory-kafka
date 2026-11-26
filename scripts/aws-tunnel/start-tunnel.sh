#!/bin/sh
set -eu

cp /run/ssh/id_key /tmp/id_key
chmod 0600 /tmp/id_key

exec ssh -N \
  -i /tmp/id_key \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile=/run/ssh/known_hosts \
  -o HostKeyAlias=observatorio-bastion \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 0.0.0.0:5432:127.0.0.1:5432 \
  "$@"
