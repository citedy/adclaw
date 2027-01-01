#!/bin/bash

# DigitalOcean Marketplace Image Cleanup
# Based on marketplace-partners/scripts/90-cleanup.sh

set -o errexit

if [[ ! -d /tmp ]]; then
  mkdir /tmp
fi
chmod 1777 /tmp

export DEBIAN_FRONTEND=noninteractive
apt-get -y update
apt-get -o Dpkg::Options::="--force-confold" upgrade -q -y --with-new-pkgs --force-yes
apt-get -y autoremove
apt-get -y autoclean

rm -rf /tmp/* /var/tmp/*
history -c
cat /dev/null > /root/.bash_history
unset HISTFILE
systemctl stop fail2ban 2>/dev/null || true
rm -f /var/lib/fail2ban/fail2ban.sqlite3*
find /var/log -mtime -1 -type f -exec truncate -s 0 {} \;
rm -rf /var/log/*.gz /var/log/*.[0-9] /var/log/*-????????
rm -rf /var/lib/cloud/instances/*
rm -f /var/lib/cloud/instance
rm -f /var/lib/cloud/data/instance-id /var/lib/cloud/data/previous-instance-id /var/lib/cloud/data/previous-datasource
rm -f /root/.ssh/authorized_keys /etc/ssh/*key*
touch /etc/ssh/revoked_keys
chmod 600 /etc/ssh/revoked_keys

printf "\nWriting zeros to securely erase unused disk space...\n"
dd if=/dev/zero of=/zerofile bs=4096 || rm /zerofile
