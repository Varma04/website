"""Dispatch only signed push events from this repository. API Gateway verifies JWTs."""
import hashlib
import json
import os
import re
import boto3

cb = boto3.client("codebuild")


def handler(event, context):
    c = event["requestContext"]["authorizer"]["jwt"]["claims"]
    ref, sha = c.get("ref",""), c.get("sha","")
    if (c.get("repository") != "Varma04/website" or str(c.get("repository_id")) != "1491587178"
            or c.get("event_name") != "push"
            or c.get("workflow_ref") != f"Varma04/website/.github/workflows/abode.yml@{ref}"
            or not re.fullmatch("refs/(heads|tags)/.+", ref)
            or not re.fullmatch("[a-f0-9]{40}", sha)):
        return {"statusCode": 403, "body": "Unexpected repository, event or workflow"}
    project = os.environ["PROD" if ref == "refs/heads/master" else "TEST"]
    build_id = (event.get("queryStringParameters") or {}).get("id")
    if build_id:
        if not re.fullmatch(re.escape(project)+":[0-9a-f-]{36}", build_id):
            return {"statusCode": 400, "body": "Unknown build"}
        builds = cb.batch_get_builds(ids=[build_id])["builds"]
        if not builds or not {"REVISION":sha,"REF_NAME":ref}.items() <= {e["name"]:e["value"] for e in builds[0]["environment"]["environmentVariables"]}.items():
            return {"statusCode": 403, "body": "Wrong revision"}
        return {"statusCode": 200, "body": builds[0]["buildStatus"]}
    token = hashlib.sha256(f"{c['run_id']}:{c['run_attempt']}:{sha}".encode()).hexdigest()
    build = cb.start_build(projectName=project, idempotencyToken=token, environmentVariablesOverride=[
        {"name":"REVISION", "type":"PLAINTEXT", "value":sha},
        {"name":"REF_NAME", "type":"PLAINTEXT", "value":ref}])["build"]
    return {"statusCode": 202, "body": json.dumps({"id":build["id"]})}
