#!/usr/bin/env bash
set -euo pipefail
repo=https://github.com/Varma04/website.git
[[ "$REVISION" =~ ^[0-9a-f]{40}$ ]]
[[ "$IMAGE_REF" =~ ^docker\.io/[a-z0-9_-]+/analytics-website@sha256:[a-f0-9]{64}$ ]]
test "$(git ls-remote "$repo" refs/heads/master | cut -f1)" = "$REVISION"
ns=$1
case "$ns" in
  verify)
    git init -q
    git fetch -q --no-tags --depth 1 "$repo" "$REVISION"
    git checkout -q --detach FETCH_HEAD
    echo "Validated master $REVISION and immutable image $IMAGE_REF"
    TZ=Asia/Kolkata date
    exit;;
  acceptance)
    port=30008
    if [[ -n "$(kubectl -n production get service analytics --ignore-not-found -o name)" ]] || [[ "$(TZ=Asia/Kolkata date +%d)" == 25 ]]; then port=30009; fi;;
  production)
    test "$(TZ=Asia/Kolkata date +%d)" = 25
    port=30008;;
  *) exit 1;;
esac
k(){ kubectl -n "$ns" "$@"; }
sed -e "s|IMAGE_BY_DIGEST|$IMAGE_REF|" -e "s/nodePort: 30008/nodePort: $port/" /pipeline/site.yaml > rendered.yaml
if [[ "$ns" == production ]]; then test "$(TZ=Asia/Kolkata date +%d)" = 25; fi
k apply -f rendered.yaml
k rollout status deploy/analytics --timeout=240s
test "$(k get deploy analytics -o jsonpath='{.status.readyReplicas}')" = 2
k get deploy,svc,pods -o wide
test "$(k get svc analytics -o jsonpath='{.spec.ports[0].nodePort}')" = "$port"
for file in index.html images/github3.jpg; do
  curl -fsS --retry 10 --retry-all-errors --retry-delay 2 --max-time 6 "http://$NODE_IP:$port/$file" -o /tmp/response
  cmp "$file" /tmp/response
  echo "PASS namespace=$ns NodePort=$port $file"
done
