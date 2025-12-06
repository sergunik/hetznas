#!/bin/bash
set -e

OLD_SERVER_IP=$1
NEW_SERVER_IP=$2

if [ -z "$OLD_SERVER_IP" ] || [ -z "$NEW_SERVER_IP" ]; then
    echo "Usage: $0 <old_server_ip> <new_server_ip>"
    exit 1
fi

echo "=== Starting data migration ==="
echo "From: $OLD_SERVER_IP"
echo "To: $NEW_SERVER_IP"

# Sync configuration files
rsync -avz --progress \
    -e "ssh -o StrictHostKeyChecking=no" \
    root@$OLD_SERVER_IP:/mnt/storage/config/ \
    root@$NEW_SERVER_IP:/mnt/storage/config/

# Sync media (can be large - consider running in background)
rsync -avz --progress \
    -e "ssh -o StrictHostKeyChecking=no" \
    root@$OLD_SERVER_IP:/mnt/storage/media/ \
    root@$NEW_SERVER_IP:/mnt/storage/media/

echo "=== Migration completed ==="