set -euo pipefail
stage=$(mktemp -d)
chmod 755 "$stage"
cp ops/jenkins/* Jenkinsfile "$stage/"
docker build -f "$stage/controller.Dockerfile" -t abode-controller "$stage"
printf 'admin:%s\n' "$(openssl rand -hex 32)" > "$stage/auth"
chmod 444 "$stage/auth"
cat > "$stage/config.json" <<'JSON'
{"Build":"build","Test":"test","Production":"i-simulated","ReleaseDocument":"release"}
JSON
cat > "$stage/aws" <<'PY'
#!/usr/bin/python3
import json, os, sys
from pathlib import Path
args=sys.argv[1:]
def opt(s): return args[args.index(s)+1]
digest="sha256:"+"b"*64
if args[:2]==['codebuild','start-build']:
    out={'build':{'id':opt('--project-name')+':'+opt('--source-version')}}
elif args[:2]==['codebuild','batch-get-builds']:
    kind,rev=opt('--ids').split(':')
    out={'builds':[{'buildStatus':'FAILED' if kind=='test' and rev.startswith('f') else 'SUCCEEDED','resolvedSourceVersion':rev,'exportedEnvironmentVariables':[{'name':'DIGEST','value':digest}]}]}
elif args[:2]==['ssm','send-command']:
    with Path('/tmp/releases').open('a') as f: f.write(json.loads(opt('--parameters'))['Revision'][0]+'\n')
    out={'Command':{'CommandId':'test'}}
elif args[:2]==['ssm','list-command-invocations']:
    out={'CommandInvocations':[{'Status':'Success','CommandPlugins':[{'Output':'SSM simulation succeeded'}]}]}
else: raise SystemExit(2)
print(json.dumps(out))
PY
chmod +x "$stage/aws"
docker run -d --name controller -v "$stage:/opt/abode:ro" -v "$stage/auth:/run/abode/auth:ro" -v "$stage/aws:/usr/local/bin/aws:ro" -e JAVA_OPTS=-Djenkins.install.runSetupWizard=false abode-controller
trap 'docker logs --tail 100 controller' EXIT
docker exec controller curl -fsS --retry 60 --retry-all-errors --retry-delay 2 http://127.0.0.1:8080/jnlpJars/jenkins-cli.jar -o /tmp/cli.jar
cli() { docker exec controller java -jar /tmp/cli.jar -s http://127.0.0.1:8080/ -auth @/run/abode/auth "$@"; }
for attempt in {1..25}; do if cli get-job Abode >/dev/null; then break; fi; sleep 2; done
master=$(printf 'a%.0s' {1..40})
develop=$(printf 'd%.0s' {1..40})
failed=$(printf 'f%.0s' {1..40})
cli build Abode -s -v -p RefName=refs/heads/develop -p Revision="$develop"
docker exec controller test ! -e /tmp/releases
cli build Abode -s -v -p RefName=refs/heads/master -p Revision="$master"
test "$(docker exec controller cat /tmp/releases)" = "$master"
if cli build Abode -s -v -p RefName=refs/heads/master -p Revision="$failed"; then exit 1; fi
test "$(docker exec controller cat /tmp/releases)" = "$master"
echo "PASS develop skips prod, passing master reaches prod, failed master skips prod (AWS responses simulated)"
