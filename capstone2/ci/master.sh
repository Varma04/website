set -euo pipefail
[[ "$REVISION" =~ ^[a-f0-9]{40}$ ]]
repo=https://github.com/Varma04/website.git
git init -q site && cd site
git fetch --no-tags -q --depth 1 "$repo" "$REVISION"
git checkout -q --detach FETCH_HEAD
echo "CodeBuild master $REVISION ($EVENT)"
bash capstone2/ci/build.sh "$REVISION"
export TESTED_SHA="$REVISION"
if [[ "$IMAGE_REF" == none ]]; then
  echo "Docker Hub image missing. Deployment blocked."
  exit 2
fi
[[ "$IMAGE_REF" =~ ^docker\.io/[a-z0-9_-]+/analytics-website@sha256:[a-f0-9]{64}$ ]]
docker pull "$IMAGE_REF"
test "$(docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$IMAGE_REF")" = "$REVISION"
test "$(git ls-remote "$repo" refs/heads/master | cut -f1)" = "$REVISION"
node=$(aws ec2 describe-instances --filters Name=tag:Project,Values=analytics-c2 Name=tag:Worker,Values=worker1 Name=instance-state-name,Values=running --query 'Reservations[].Instances[].InstanceId' --output text)
[[ "$node" =~ ^i-[a-f0-9]+$ ]] || { echo 'Jenkins worker unavailable. Run Terraform and Ansible first.'; exit 1; }
id=$(aws ssm send-command --document-name AWS-RunShellScript --instance-ids "$node" --parameters "$(jq -nc --arg c "/opt/analytics/launch $REVISION $IMAGE_REF" '{commands:[$c]}')" --query Command.CommandId --output text)
for i in $(seq 1 100); do
  if result=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$node" --output json); then
    case "$(jq -r .Status <<<"$result")" in
      Pending|Delayed|InProgress) sleep 6; continue;;
    esac
    jq -r '.StandardOutputContent, .StandardErrorContent' <<<"$result"
    test "$(jq -r .Status <<<"$result")" = Success
    export VERIFIED_IMAGE="$IMAGE_REF"
    break
  fi
  sleep 5
done
test -n "${VERIFIED_IMAGE:-}"
