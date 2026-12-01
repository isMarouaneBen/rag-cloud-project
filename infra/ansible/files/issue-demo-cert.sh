#!/bin/sh
set -eu
domain=$1
root=/var/www/eki-acme
mkdir -p "$root"
if [ -s "/etc/letsencrypt/live/$domain/fullchain.pem" ]; then exit 0; fi
# Serve only ACME challenge files while obtaining the first certificate.
previous=$(docker ps -q --filter 'name=^/eki-frontend-proxy$')
image=nginx:1.27-alpine
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
restore() {
    docker rm -f eki-acme-bootstrap >/dev/null 2>&1 || true
    if [ -n "$previous" ]; then docker start "$previous" >/dev/null; fi
}
if [ -n "$previous" ]; then docker stop "$previous" >/dev/null; fi
trap restore EXIT
docker run -d --name eki-acme-bootstrap -p 80:80 \
    -v "$root:/usr/share/nginx/html:ro" "$image" >/dev/null
certbot certonly --non-interactive --agree-tos --register-unsafely-without-email \
    --webroot -w "$root" -d "$domain"
