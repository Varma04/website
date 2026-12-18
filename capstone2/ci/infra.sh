#!/usr/bin/env bash
set -euo pipefail
trap 'echo "infra step failed at line $LINENO"' ERR
umask 077
version=1.11.4
name=terraform_${version}_linux_amd64.zip
url=https://releases.hashicorp.com/terraform/$version
curl -fsS --retry 3 "$url/$name" -o "$name"
curl -fsS --retry 3 "$url/terraform_${version}_SHA256SUMS" | grep " $name$" | sha256sum -c -
unzip -oq "$name" terraform -d /usr/local/bin
export TF_IN_AUTOMATION=1 TF_INPUT=0
export TF_VAR_profile=$PROFILE
if ! aws s3 cp "s3://$STATE_BUCKET/lab/key" /tmp/key --only-show-errors 2>/dev/null; then
  test "$OP" = apply
  test "$(aws s3api list-objects-v2 --bucket "$STATE_BUCKET" --prefix lab/ --no-paginate --query KeyCount --output text)" = 0
  ssh-keygen -q -t ed25519 -N '' -f /tmp/key
  aws s3 cp /tmp/key "s3://$STATE_BUCKET/lab/key" --sse AES256 --only-show-errors
fi
chmod 600 /tmp/key
export TF_VAR_public_key="$(ssh-keygen -y -f /tmp/key)"
tf(){ terraform -chdir=terraform "$@"; }
tf init -no-color -backend-config="bucket=$STATE_BUCKET" -backend-config=key=lab/terraform.tfstate -backend-config=region=ap-south-1 -backend-config=use_lockfile=true
tf validate -no-color
if [ "$OP" = destroy ]; then
  tf destroy -no-color -auto-approve
  exit
fi
if [ "$OP" = apply ]; then
  tf apply -no-color -auto-approve -compact-warnings
fi
tf output -json nodes > /tmp/nodes
curl -fsS --retry 3 https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb -o /tmp/ssm.deb
dpkg -i /tmp/ssm.deb
python3 -m pip install --disable-pip-version-check -q 'ansible-core>=2.17,<2.20'
python3 - <<'PY'
import json
nodes=json.load(open('/tmp/nodes'))
with open('/tmp/lab.ini','w') as f:
 for n,d in sorted(nodes.items()):
  print(n,'ansible_host='+d['id'],'private_ip='+d['ip'],file=f)
PY
export ANSIBLE_SSH_ARGS='-o ProxyCommand="aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p" -o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes -o ConnectTimeout=20 -o ControlMaster=auto -o ControlPersist=180s'
export ANSIBLE_PIPELINING=True
export ANSIBLE_NOCOLOR=True
ansible-playbook -i /tmp/lab.ini --private-key=/tmp/key -u ubuntu ansible/site.yml
