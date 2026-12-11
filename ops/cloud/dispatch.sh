set -euo pipefail
test "$CODEBUILD_WEBHOOK_EVENT" = PUSH
[[ "$CODEBUILD_RESOLVED_SOURCE_VERSION" =~ ^[0-9a-f]{40}$ ]]
# Keep the Git ref out of shell expressions and SSM document interpolation.
payload=$(jq -nc --arg r "$CODEBUILD_WEBHOOK_HEAD_REF" --arg c "$CODEBUILD_RESOLVED_SOURCE_VERSION" '{RefName:[$r],Revision:[$c]}')
command_id=$(aws ssm send-command --document-name "$DOCUMENT" --instance-ids "$CONTROLLER" --parameters "$payload" --query Command.CommandId --output text)
aws ssm wait command-executed --command-id "$command_id" --instance-id "$CONTROLLER" || {
  aws ssm get-command-invocation --command-id "$command_id" --instance-id "$CONTROLLER"
  exit 1
}
echo "Jenkins accepted $CODEBUILD_WEBHOOK_HEAD_REF at $CODEBUILD_RESOLVED_SOURCE_VERSION"
