set -euo pipefail
[[ "$DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]
[[ "$REVISION" =~ ^[0-9a-f]{40}$ ]]
test "$(git rev-parse HEAD)" = "$REVISION"
image="$REPOSITORY_URI@$DIGEST"
aws ecr get-login-password | docker login --username AWS --password-stdin "${REPOSITORY_URI%%/*}"
docker pull "$image"
test "$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")" = "$REVISION"
container=$(docker run -d -p 127.0.0.1::80 "$image")
trap 'docker logs "$container"; docker rm -f "$container" >/dev/null' EXIT
port=$(docker port "$container" 80/tcp | head -1)
curl -fsS --retry 15 --retry-connrefused --retry-delay 1 --max-time 5 "http://$port/" -o /dev/null
python3 -I - "http://$port" . <<'CHECK'
__HTTP_CHECK__
CHECK
