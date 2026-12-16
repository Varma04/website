set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
repo=https://github.com/Varma04/website.git
if [[ -n "${CODEBUILD_WEBHOOK_HEAD_REF:-}" ]]; then
  ref="$CODEBUILD_WEBHOOK_HEAD_REF"
  sha="$CODEBUILD_RESOLVED_SOURCE_VERSION"
  test "$(git rev-parse HEAD)" = "$sha"
else
  ref=${REF_NAME:-refs/heads/develop}
  sha=${REVISION:?missing revision}
  [[ "$sha" =~ ^[a-f0-9]{40}$ ]]
  git init -q source
  cd source
  git fetch -q --no-tags --depth 1 "$repo" "$sha"
  git checkout -q --detach FETCH_HEAD
fi
[[ "$sha" =~ ^[a-f0-9]{40}$ ]]
[[ "$ref" =~ ^refs/(heads|tags)/.+$ ]]
if [[ "$ref" == refs/heads/master ]]; then
  test -n "${SITE_BUCKET:-}"
  test "$(git ls-remote "$repo" refs/heads/master | cut -f1)" = "$sha"
else
  test -z "${SITE_BUCKET:-}"
fi
export SOURCE_SHA="$sha" SOURCE_REF="$ref"
base=/opt/abode
jobs=/tmp/abode-jobs
mkdir -p "$base" "$jobs"
chown 1000:1000 "$jobs"
chmod 700 "$jobs"
# EMBED_TRUSTED_FILES
python3 -m pip install -q --disable-pip-version-check 'ansible-core>=2.17,<2.20'
ansible-playbook -i localhost, "$base/provision.yml"
auth=$(mktemp)
printf 'admin:%s\n' "$(openssl rand -hex 32)" > "$auth"
chown 1000:1000 "$auth"
chmod 400 "$auth"
docker run -d --name controller --network host -v "$base:/opt/abode:ro" \
  -v "$auth:/run/abode/auth:ro" -v "$jobs:/run/jobs" \
  -e JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx768m" \
  abode-controller --httpListenAddress=127.0.0.1
cleanup() {
  docker rm -f controller website >/dev/null 2>&1 || true
  rm -f "$auth"
}
trap cleanup EXIT
docker exec controller curl -fsS --retry 70 --retry-all-errors --retry-delay 2 \
  http://127.0.0.1:8080/jnlpJars/jenkins-cli.jar -o /tmp/cli.jar
cli() { docker exec controller java -jar /tmp/cli.jar -s http://127.0.0.1:8080/ -auth @/run/abode/auth "$@"; }
for attempt in {1..25}; do if cli get-job Abode >/dev/null; then break; fi; sleep 2; done
cli build Abode -s -v -p RefName="$ref" -p Revision="$sha" &
pipeline=$!
stage() {
  local name="$1" digest="$2" request="$jobs/$1.request"
  for attempt in {1..160}; do
    if [[ -f "$request" ]]; then break; fi
    kill -0 "$pipeline"
    sleep 1
  done
  test "$(cat "$request")" = "$sha $digest"
  echo "Jenkins requested $name for $sha"
}
done_stage() {
  echo "$2" > "$jobs/$1.out"
  mv "$jobs/$1.out" "$jobs/$1.done"
}
stage build none
docker build --pull --label "org.opencontainers.image.revision=$sha" -t abode-site .
digest=$(docker image inspect -f '{{.Id}}' abode-site)
done_stage build "$digest"
stage test "$digest"
docker run --name website -d -p 127.0.0.1::80 "$digest"
endpoint=$(docker port website 80/tcp | head -1)
mkdir -p /tmp/verified/images
for file in index.html images/github3.jpg; do
  test -s "$file"
  test ! -L "$file"
  path="$file"
  if [[ "$file" == index.html ]]; then path=''; fi
  curl -fsS --retry 15 --retry-all-errors --retry-delay 1 --max-time 5 "http://$endpoint/$path" -o "/tmp/verified/$file"
  cmp "/tmp/verified/$file" "$file"
done
export VERIFIED_SHA="$sha"
done_stage test 'HTTP checks passed'
if [[ "$ref" == refs/heads/master ]]; then
  stage prod "$digest"
  test "$(git ls-remote "$repo" refs/heads/master | cut -f1)" = "$sha"
  for file in images/github3.jpg index.html; do
    aws s3 cp "/tmp/verified/$file" "s3://$SITE_BUCKET/$file" --only-show-errors \
      --cache-control 'public,max-age=10,must-revalidate' --metadata "revision=$sha"
  done
  export RELEASED_SHA="$sha"
  done_stage prod 'Production files uploaded'
fi
wait "$pipeline"
echo "PASS $ref at $sha"
