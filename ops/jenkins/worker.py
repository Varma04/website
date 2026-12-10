"""Trusted Jenkins jobs. Job1 prints only the immutable digest on stdout."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def aws(*args):
    result = subprocess.check_output(["aws", *args, "--output", "json", "--no-cli-pager"], text=True)
    return json.loads(result)


def valid(pattern, value):
    if not re.fullmatch(pattern, value):
        raise ValueError(f"Invalid parameter for {pattern}")
    return value


def release(settings, revision, digest):
    result = aws("ssm", "send-command", "--instance-ids", settings["Production"],
                 "--document-name", settings["ReleaseDocument"],
                 "--parameters", json.dumps({"Revision": [revision], "Digest": [digest]}))
    command = result["Command"]["CommandId"]
    for _ in range(150):
        time.sleep(5)
        # Listing is empty until SSM has registered the command invocation.
        rows = aws("ssm", "list-command-invocations", "--command-id", command, "--details")["CommandInvocations"]
        if rows and rows[0]["Status"] not in {"Pending", "InProgress", "Delayed", "Cancelling"}:
            print(rows[0]["CommandPlugins"][0].get("Output", ""), file=sys.stderr)
            if rows[0]["Status"] != "Success":
                raise RuntimeError(f"Production command {command}: {rows[0]['Status']}")
            return
    raise TimeoutError(command)


def run(kind):
    settings = json.loads(Path("/opt/abode/config.json").read_text())
    revision = valid(r"[0-9a-f]{40}", os.environ["Revision"])
    variables = {"REVISION": revision}
    if kind in {"test", "prod"}:
        variables["DIGEST"] = valid(r"sha256:[0-9a-f]{64}", os.environ["Digest"])
    if kind == "prod":
        return release(settings, revision, variables["DIGEST"])
    project = settings[{"build": "Build", "test": "Test"}[kind]]
    overrides = [{"name": k, "value": v, "type": "PLAINTEXT"} for k, v in variables.items()]
    job = aws("codebuild", "start-build", "--project-name", project, "--source-version", revision,
              "--environment-variables-override", json.dumps(overrides))["build"]["id"]
    print(f"CodeBuild {job}", file=sys.stderr, flush=True)
    for _ in range(210):
        row = aws("codebuild", "batch-get-builds", "--ids", job)["builds"][0]
        if row["buildStatus"] != "IN_PROGRESS":
            if row["buildStatus"] != "SUCCEEDED" or row.get("resolvedSourceVersion") != revision:
                raise RuntimeError(f"{job}: {row['buildStatus']}, logs {row.get('logs', {}).get('deepLink')}")
            if kind == "build":
                digest = next(v["value"] for v in row["exportedEnvironmentVariables"] if v["name"] == "DIGEST")
                print(valid(r"sha256:[0-9a-f]{64}", digest))
            return
        time.sleep(10)
    raise TimeoutError(job)


if __name__ == "__main__":
    run(sys.argv[1])
