#!/bin/bash
set -euo pipefail
revision=$1
digest=$2
[[ "$revision" =~ ^[0-9a-f]{40}$ && "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
exec 9>/run/abode-release.lock
flock -w 240 9
source /opt/abode/site.env
tip() { git ls-remote --exit-code "$GIT_URL" refs/heads/master | cut -f1; }
head_sha=$(tip)
if [[ "$head_sha" != "$revision" ]]; then
  echo "Skipped superseded master revision $revision (current $head_sha)"
  exit 0
fi
route=/etc/nginx/abode-route.conf
active=$(sed -n 's@.*127.0.0.1:\([0-9]*\);@\1@p' "$route")
case "$active" in 18081) port=18082 ;; 18082) port=18081 ;; *) exit 2 ;; esac
image="$REPOSITORY_URI@$digest"
candidate="abode-$port"
aws ecr get-login-password | docker login --username AWS --password-stdin "${REPOSITORY_URI%%/*}"
docker pull "$image"
test "$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")" = "$revision"
if docker container inspect "$candidate" >/dev/null 2>&1; then docker rm -f "$candidate"; fi
docker run -d --restart unless-stopped --name "$candidate" -p "127.0.0.1:$port:80" "$image"
ready() { curl -fsS --max-time 5 --retry 10 --retry-connrefused --retry-delay 1 "$1" -o /dev/null; }
if ! ready "http://127.0.0.1:$port/" || ! ready "http://127.0.0.1:$port/images/github3.jpg"; then
  docker logs "$candidate"
  docker rm -f "$candidate"
  exit 1
fi
# A newer push may have arrived during the pull and startup.
head_sha=$(tip)
if [[ "$head_sha" != "$revision" ]]; then
  docker rm -f "$candidate"
  echo "Skipped superseded master revision $revision (current $head_sha)"
  exit 0
fi
replace_route() {
  printf 'proxy_pass http://127.0.0.1:%s;\n' "$1" > "$route.next"
  mv "$route.next" "$route"
}
replace_route "$port"
if ! nginx -t || ! systemctl reload nginx || ! ready "http://127.0.0.1/"; then
  replace_route "$active"
  nginx -t && systemctl reload nginx
  exit 1
fi
echo "Production serves $revision from $image on port $port"
