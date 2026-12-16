set -euo pipefail
[[ "$REVISION" =~ ^[0-9a-f]{40}$ ]]
test "$(git rev-parse HEAD)" = "$REVISION"
registry=${REPOSITORY_URI%%/*}
aws ecr get-login-password | docker login --username AWS --password-stdin "$registry"
tag="build-${CODEBUILD_BUILD_ID##*:}"
docker build --pull --label "org.opencontainers.image.revision=$REVISION" -t "$REPOSITORY_URI:$tag" .
docker push "$REPOSITORY_URI:$tag"
DIGEST=$(aws ecr describe-images --repository-name "${REPOSITORY_URI#*/}" --image-ids imageTag="$tag" --query 'imageDetails[0].imageDigest' --output text)
[[ "$DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]
export DIGEST
