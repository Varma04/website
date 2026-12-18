"""Package the exact reviewed files for the manually administered Terraform runner."""
import base64, io, json, pathlib, sys, tarfile
root=pathlib.Path(__file__).resolve().parents[1]
def spec(operation,vpc,subnet,ami,lifetime=90):
    assert operation in ('apply','configure','destroy')
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w:gz') as t:
        for name in ['terraform/main.tf','ansible','k8s','ci/infra.sh','Jenkinsfile']:
            if (root/name).exists():
                t.add(root/name,arcname=name)
    payload=base64.b64encode(buf.getvalue()).decode()
    assert all(i.replace('-','').isalnum() for i in [vpc,subnet,ami])
    cmd=f"""set -eu
mkdir -p /tmp/analytics && cd /tmp/analytics
echo '{payload}' | base64 -d | tar xz
export OP={operation} TF_VAR_vpc={vpc} TF_VAR_subnet={subnet} TF_VAR_ami={ami} TF_VAR_lifetime={int(lifetime)}
bash ci/infra.sh"""
    return json.dumps({'version':'0.2','env':{'shell':'bash'},'phases':{'build':{'commands':[cmd]}}})
if __name__=='__main__':
    print(spec(*sys.argv[1:]))
