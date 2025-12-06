#!/bin/bash
set -e

echo "=== Running Health Checks ==="

# Check Docker is running
if ! systemctl is-active --quiet docker; then
    echo "❌ Docker is not running"
    exit 1
fi
echo "✓ Docker is running"

# Check all containers are up
EXPECTED_CONTAINERS=("portainer" "jellyfin" "radarr" "jellyseerr" "prowlarr" "qbittorrent" "immich_server")
for container in "${EXPECTED_CONTAINERS[@]}"; do
    if ! docker ps --format '{{.Names}}' | grep -q "^${container}$"; then
        echo "❌ Container $container is not running"
        exit 1
    fi
    echo "✓ Container $container is running"
done

# Check volume is mounted
if ! mountpoint -q /mnt/storage; then
    echo "❌ Storage volume is not mounted"
    exit 1
fi
echo "✓ Storage volume is mounted"

# Check service endpoints
check_endpoint() {
    local port=$1
    local name=$2
    if curl -sf -o /dev/null "http://localhost:${port}" || curl -sf -o /dev/null "http://localhost:${port}/health"; then
        echo "✓ $name is responding on port $port"
    else
        echo "⚠ $name might not be fully ready on port $port (this may be normal during startup)"
    fi
}

check_endpoint 9000 "Portainer"
check_endpoint 8096 "Jellyfin"
check_endpoint 7878 "Radarr"
check_endpoint 8097 "Jellyseerr"
check_endpoint 9696 "Prowlarr"
check_endpoint 8080 "qBittorrent"
check_endpoint 2283 "Immich"

echo "=== All critical health checks passed ==="
exit 0