#!/bin/bash
set -euo pipefail
domain=$1
image=$2
config=$3
exec 9>/run/lock/eki-demo.lock
flock -x 9
net=eki-demo
api=eki-backend-auth
proxy=eki-frontend-proxy
old_api=
old_proxy=
new_api=
new_proxy=
docker network inspect "$net" >/dev/null 2>&1 || docker network create "$net" >/dev/null
docker image inspect "$image" >/dev/null
# Validate the exact proxy configuration and certificate before the cutover.
proxy_args=(--network "$net" -v "$config:/etc/nginx/conf.d/default.conf:ro" -v /etc/letsencrypt:/etc/letsencrypt:ro -v /var/www/eki-acme:/var/www/eki-acme:ro)
docker run --rm "${proxy_args[@]}" nginx:1.27-alpine nginx -t
rollback() {
    if [ -n "$new_proxy" ]; then docker rm -f "$new_proxy"; fi
    if [ -n "$new_api" ]; then docker rm -f "$new_api"; fi
    if [ -n "$old_api" ]; then docker rename "$old_api" "$api" && docker start "$api"; fi
    if [ -n "$old_proxy" ]; then docker rename "$old_proxy" "$proxy" && docker start "$proxy"; fi
}
trap rollback ERR
if docker container inspect "$api" >/dev/null 2>&1; then
    docker rename "$api" "$api-previous-$$"
    old_api="$api-previous-$$"
    docker stop "$old_api" >/dev/null
fi
# Hardened container: read-only root filesystem, no Linux capabilities, no privilege escalation,
# bounded process count. The image already runs as an unprivileged user. No memory cap: the
# demo VM is small and an OOM kill would look like a random outage.
new_api=$(docker run -d --name "$api" --network "$net" --restart unless-stopped \
    --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop ALL \
    --security-opt no-new-privileges:true --pids-limit 256 \
    -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
    -p 127.0.0.1:8001:8000 --env-file /opt/eki/eki.env --env-file /etc/eki/auth.env \
    "$image" serve --host 0.0.0.0 --port 8000)
curl -fsS --retry 30 --retry-delay 2 --retry-all-errors http://127.0.0.1:8001/health/ready | python3 -c 'import json,sys; assert json.load(sys.stdin)["frontend"]'
if docker container inspect "$proxy" >/dev/null 2>&1; then
    docker rename "$proxy" "$proxy-previous-$$"
    old_proxy="$proxy-previous-$$"
    docker stop "$old_proxy" >/dev/null
fi
new_proxy=$(docker run -d --name "$proxy" --restart unless-stopped "${proxy_args[@]}" -p 80:80 -p 443:443 nginx:1.27-alpine)
curl -fsS --retry 10 --retry-all-errors --retry-delay 1 --resolve "$domain:443:127.0.0.1" "https://$domain/health/ready" | python3 -c 'import json,sys; assert json.load(sys.stdin)["frontend"]'
trap - ERR
for retired in "$old_api" "$old_proxy"; do
    if [ -n "$retired" ]; then docker rm "$retired" >/dev/null; fi
done
