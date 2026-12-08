#!/usr/bin/env sh
# R11 · One RustFS node of three (data/rustfs, "Arranca los nodos"): run on rustfs-1, -2 and -3,
# each with the Personal network at 10.0.0.1N and the three names in /etc/hosts.
#
#   RUSTFS_SECRET_KEY=… sh deploy/isard/node.sh 10.0.0.11     # this node's Personal address
#
# The node listens only on its Personal address: with --network host, ":9000" would also open it on
# the Wireguard network, to the whole centre. Only nginx (rustfs-1, port 80) faces Wireguard.
set -eu
NODE=${1:?"usage: node.sh <this node's Personal address, 10.0.0.1N>"}
: "${RUSTFS_SECRET_KEY:?set RUSTFS_SECRET_KEY (the cluster's admin password, never in git)}"
sudo mkdir -p /srv/rustfs
sudo chown 10001:10001 /srv/rustfs
docker rm -f rustfs >/dev/null 2>&1 || true
# The same command on the three nodes: one disk each (/srv/rustfs), the three of them one erasure
# set. With 3 disks the parity is 1 (EC Parity: 1): any one node may be down.
docker run -d --name rustfs --network host --restart unless-stopped \
  -v /srv/rustfs:/data \
  -e RUSTFS_VOLUMES="http://rustfs-{1...3}:9000/data" \
  -e RUSTFS_ADDRESS="$NODE:9000" \
  -e RUSTFS_CONSOLE_ENABLE=false \
  -e RUSTFS_ACCESS_KEY=admin \
  -e RUSTFS_SECRET_KEY="$RUSTFS_SECRET_KEY" \
  rustfs/rustfs:1.0.6
