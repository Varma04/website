"""Offline policy tests. None of these tests contacts AWS, Docker Hub or Kubernetes."""
import datetime as dt
from pathlib import Path
import os, subprocess, tempfile, unittest
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
class Delivery(unittest.TestCase):
    def test_shell(self):
        for name in ['ci/build.sh','ci/master.sh','ci/infra.sh','ansible/launch','ansible/rollout.sh']:
            subprocess.run(['bash','-n',ROOT/name],check=True)
    def test_release_clock(self):
        # The isolated shell doubles below have no network, no kubeconfig and no live credentials.
        with tempfile.TemporaryDirectory() as work:
            tmp=Path(work)
            sha='f'*40
            for cmd,body in {'git':'echo "$REVISION"','date':'test "$TZ" = Asia/Kolkata || exit 3; echo "$TEST_DAY"',
                    'kubectl':'echo "$*" >> calls; exit 8','curl':'exit 6'}.items():
                p=tmp/cmd
                p.write_text('#!/bin/sh\n'+body+'\n')
                p.chmod(0o755)
            script=(ROOT/'ansible/rollout.sh').read_text().replace('/pipeline/site.yaml',str(ROOT/'k8s/site.yaml'))
            for utc,allowed in [('2026-12-24T18:29',False),('2026-12-24T18:30',True),('2026-12-25T18:29',True),('2026-12-25T18:30',False)]:
                instant=dt.datetime.fromisoformat(utc+'+00:00').astimezone(ZoneInfo('Asia/Kolkata'))
                (tmp/'calls').write_text('')
                env=dict(REVISION=sha,IMAGE_REF='docker.io/example/analytics-website@sha256:'+'a'*64,PATH=str(tmp)+':/usr/bin:/bin',TEST_DAY=instant.strftime('%d'))
                r=subprocess.run(['bash','-c',script,'rollout','production'],cwd=tmp,env=env)
                self.assertEqual('production apply' in (tmp/'calls').read_text(),allowed)
                self.assertEqual(r.returncode,8 if allowed else 1)
                print('Policy test',instant.isoformat(),'eligible' if allowed else 'blocked')
    def test_immutable_image_and_service(self):
        y=(ROOT/'k8s/site.yaml').read_text()
        for v in ['replicas: 2','image: IMAGE_BY_DIGEST','type: NodePort','nodePort: 30008','containerPort: 8080']:
            self.assertIn(v,y)
        self.assertIn("== '25'", (ROOT/'Jenkinsfile').read_text())
        self.assertIn("35 4 25 * *", (ROOT.parent/'.github/workflows/analytics.yml').read_text())
if __name__=='__main__':
    unittest.main(verbosity=2)
