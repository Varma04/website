#!/usr/bin/env bash
set -euo pipefail
sha=${1:?commit}
[[ "$sha" =~ ^[0-9a-f]{40}$ ]]
test "$(git rev-parse HEAD)" = "$sha"
docker build --pull --label "org.opencontainers.image.revision=$sha" -f capstone2/Dockerfile -t "analytics:$sha" .
cid=$(docker run -d -p 127.0.0.1::8080 "analytics:$sha")
trap 'docker rm -f "$cid" >/dev/null' EXIT
url=http://$(docker port "$cid" 8080/tcp | head -1)
for path in index.html images/github3.jpg; do
  curl -fsS --retry 15 --retry-delay 1 --retry-all-errors --max-time 5 "$url/$path" -o /tmp/actual
  cmp "$path" /tmp/actual
  echo "HTTP test passed: $path"
done
docker image inspect --format '{{.Id}}' "analytics:$sha"
