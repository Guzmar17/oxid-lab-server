#!/usr/bin/env bash
# R12 · The Azure machine joins Isard's network: the account's WireGuard config as a service that
# comes back after a reboot. Run on your laptop; it copies the file and starts the tunnel there.
#
#   isard vpn config                     # ~/.config/isard/isard-vpn.conf (it holds your private key)
#   isard vpn down                       # one tunnel per account: the laptop's goes, Azure's stays
#   deploy/azure/wireguard.sh ecb-<nom>.francecentral.cloudapp.azure.com
set -euo pipefail

HOST=${1:?"usage: wireguard.sh <host>"}
CONF=${CONF:-$HOME/.config/isard/isard-vpn.conf}

test -f "$CONF" || { echo "no $CONF: run 'isard vpn config' first"; exit 1; }

# Without the DNS line: wg-quick would make Isard's DNS server Azure's only one. That server is
# reached only through the tunnel, so with the tunnel down Azure would resolve no name at all
# (not even its own updates or Let's Encrypt for Caddy), and wg-quick also needs resolvconf for it.
# The file holds the private key: 600, root's, and it never goes through git.
grep -vi '^[[:space:]]*DNS[[:space:]]*=' "$CONF" | ssh "azureuser@$HOST" \
  'sudo install -d -m 700 /etc/wireguard && sudo tee /etc/wireguard/isard.conf >/dev/null && sudo chmod 600 /etc/wireguard/isard.conf'

# wg-quick@isard: the tunnel as a systemd service, enabled, so it comes back after a reboot.
ssh "azureuser@$HOST" 'sudo apt-get install -y wireguard-tools >/dev/null &&
  sudo systemctl enable --now wg-quick@isard && sudo wg show isard'
