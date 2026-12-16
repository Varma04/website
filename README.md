# Abode Software website delivery

The application is the original `hshar/website` homepage and background image. The first two jobs run on every branch or tag push. Only a passing release from the current `master` commit can change the running website.

| GitHub event | Jenkins jobs | Result |
| --- | --- | --- |
| Push to `develop`, a feature branch or a tag | Job1-build → Job2-test | Build and test an isolated candidate |
| Push or merge to `master` | Job1-build → Job2-test → Job3-prod | Publish the two files verified inside the container |
| Failed build or test | Pipeline stops | The previous site stays live |
| Older master build finishes late | The release checks the latest master SHA | The previous site stays live |

## Live deployment in Mumbai

The **abode-demo** stack uses the template in [ops/demo/stack.json](ops/demo/stack.json). It runs Jenkins inside an isolated CodeBuild worker for each push. No persistent EC2 host, public Jenkins login, GitHub token in the repo or container registry is required. CloudFront serves the static product over HTTPS from a private S3 bucket. Only the two verified files are published. The Docker container runs during testing.

- [Open the production website](https://d2wkjzlqtrkbrf.cloudfront.net/). [CloudFormation](https://ap-south-1.console.aws.amazon.com/cloudformation/home?region=ap-south-1#/stacks) lists the website under **abode-demo → Outputs → WebsiteUrl**.
- The [push workflow](.github/workflows/abode.yml) obtains a short-lived GitHub OIDC token. API Gateway verifies the issuer and audience. Lambda verifies the repository ID, workflow path, push event, ref and commit before submitting the build and reporting its status. The workflow contains no AWS access keys. The AWS GitHub connection is independent of this trigger.
- [CodeBuild](https://ap-south-1.console.aws.amazon.com/codesuite/codebuild/projects?region=ap-south-1) runs **abode-demo-check** on pushes outside master and **abode-demo-release** on master. Separate IAM roles keep the test project from publishing files.
- Each worker uses Ansible to provision Jenkins with Pipeline and Timestamper. The stack embeds the [Jenkinsfile](Jenkinsfile) and its three child jobs. The controller interacts with its own worker through a per-build directory. No Docker socket or AWS key is mounted in Jenkins.
- Job1 builds the Dockerfile from the exact commit. Job2 starts that image ID and compares the homepage and background against the checked-out files over HTTP. Job3 requests upload of those verified responses only for the current master SHA. The two S3 writes are sequential. For a rollback, revert the release through a new commit and allow the pipeline to run again.
- Work in feature branches, merge reviewed changes to develop and use a develop-to-master pull request after the check project passes. Check the **Build logs** tab and exported variables in CodeBuild. A successful develop run has a VERIFIED_SHA and no RELEASED_SHA. A successful master release has matching values. Jenkins is removed at the end of each run. CloudWatch logs expire in three days.
- The worker uses Linux general1.small with a 15-minute timeout. One worker per project is allowed at a time. The workflow retries submissions when the worker is busy. A sustained backlog beyond the retry window requires rerunning the failed workflow. Monitor build minutes, S3 storage and requests, CloudFront traffic, API Gateway requests, Lambda and CloudWatch logs. Actual cost depends on usage and AWS allowances.
- Regenerate the deployed template with `python3 ops/demo/generate.py > ops/demo/stack.json`. For changes to the trusted build scripts or pipeline, update the stack explicitly. After recreating the stack, use its PushUrl output for ENDPOINT in the workflow. To retire this installation, delete only the dedicated stack. Its private S3 bucket is retained for recovery and continues using storage until emptied and deleted. The GitHub connection is separate.

## Optional two-server deployment

The rest of this guide describes the separate persistent EC2 and ECR version in `ops/cloudformation.json`. Running both stacks creates duplicate triggers and adds costs. Use the on-demand stack above for this project.

### Check the account before launching

For a zero-charge demonstration, first verify that the target account has an active AWS Free Plan, remaining credits and enough time to run the demonstration. Check **Cost and Usage** on AWS Console Home or run the following read-only command in an authenticated AWS CLI.

```bash
aws freetier get-account-plan-state --region us-east-1 \
  --query '[accountPlanType,accountPlanStatus,accountPlanRemainingCredits,accountPlanExpirationDate]'
```

Proceed only if the result shows `FREE`, `ACTIVE`, positive credits and a future expiration date. Stop if a service requires a plan upgrade or the check is unavailable. A paid account can incur charges even when a service has a free monthly allowance. The stack uses a t3.small Jenkins controller and a t3.micro application host. Both consume credits while running. Remove the dedicated stack when the demonstration ends to conserve credits.

[AWS Free Plan](https://aws.amazon.com/free/) · [EC2 eligibility](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html)

### Install the two-server version from the AWS console

1. Fork `https://github.com/hshar/website` into a GitHub account you control. This project uses a public fork so the production host can verify the current master commit without storing a GitHub credential.
2. In the target AWS region, open **Developer Tools → Settings → Connections → Create connection → GitHub**. Complete the GitHub App installation for the fork and wait for **Available**. Copy the new `arn:aws:codeconnections:...` connection ARN. The installing user needs repository administration rights for the webhook.
3. In **CloudFormation → Create stack → With new resources**, upload `ops/cloudformation.json` (also provided separately at the top of the distribution). Supply a stack name, the fork as `owner/repo`, the connection ARN, a VPC, a public subnet in that same VPC with an Internet Gateway route, and the IPv4 CIDR allowed to view the website. For a one-person demonstration use your public IPv4 address followed by `/32`. Acknowledge creation of IAM resources.
4. Wait for **CREATE_COMPLETE**. Both EC2 machines signal only after Ansible finishes. The controller also verifies that it can contact the Jenkins pipeline. The stack creates the CodeBuild webhook. The first successful master push brings the website online.
5. For the first run, push the prepared `develop` branch **after** the webhook exists. Open a pull request from `develop` to `master` in your fork, confirm the develop test passed in Jenkins and merge. In **CloudFormation → Outputs → Website**, open the URL from an allowed client. For ongoing work, branch from develop, merge reviewed features back into develop, then release through a develop-to-master pull request. Configure the fork's branch rules to require pull requests and prevent force pushes to master.

### Publish the prepared branch from the distribution

The companion Git bundle contains the upstream history, original master and the implementation on develop. From the directory containing `website.bundle`, substitute your actual fork name below. Use a fresh directory and an authenticated GitHub Git client.

```bash
git clone -b develop website.bundle abode-website
cd abode-website
git remote rename origin bundle
git remote add origin https://github.com/YOUR-ACCOUNT/YOUR-FORK.git
git fetch origin
git push -u origin develop
```

A fork with existing work on develop may reject this push. Merge the prepared commit through a feature branch in that case. Keep the fork's existing history.

## Inspect a run

The webhook CodeBuild project receives one GitHub push and submits the ref and commit to Jenkins over Systems Manager. Its successful status confirms Jenkins accepted the event. Inspect the **Abode** Jenkins run for the final result. Each child job prints the CodeBuild ID or production command result.

- **Job1-build** starts an isolated x86 CodeBuild worker for the exact commit. Docker copies the product to `/var/www/html` on the pinned `hshar/webapp` base. Job1 pushes the candidate to ECR and records its manifest digest. Develop builds also need a temporary candidate image so the second worker can test that exact artifact.
- **Job2-test** pulls that digest on another CodeBuild worker. It compares the revision label and checks the HTTP response bytes for `/` and `/images/github3.jpg` against the same Git checkout.
- **Job3-prod** sends a restricted SSM command to the application host. The host verifies the live master SHA under a release lock, starts the candidate on the idle loopback port, checks the HTTP responses and changes the nginx upstream. An unsuccessful switch restores the previous route. A later master push cannot be overwritten by an already superseded queued build.

Jenkins listens on the controller's loopback address. Use the controller ID from stack outputs and a local AWS CLI with the Session Manager plugin to open the UI.

```bash
aws ssm start-session --target YOUR-CONTROLLER-ID \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8080"],"localPortNumber":["8080"]}' \
  --region YOUR-REGION
```

Open `http://127.0.0.1:8080/`. An authorized administrator can retrieve the generated local login on the **controller** through EC2 → Connect → Session Manager with `sudo cat /etc/abode/auth`. Keep this value in the administrator session.

## Acceptance checks

1. Push a develop change. Save its commit SHA and Jenkins run number. Verify Job1 and Job2 succeeded and the prod stage was skipped.
2. Merge the release to master. Verify all jobs succeeded, the Job1 digest matches the Job3 output, and the production URL shows the correct homepage and image.
3. In a disposable feature branch, remove the background image and push. The container can build, but Job2 must fail, and the production URL must continue serving the previously released image. For a rollback of a released application change, revert it through a new master commit so the same tests run before release.

## Operate the stack

- Ansible installs the host packages and services. The CloudFormation template embeds trusted Jenkins job definitions and buildspecs. Application commits cannot change the controller configuration automatically. After changing infrastructure code, regenerate the template with `python3 ops/cloud/template.py > ops/cloudformation.json`. For existing hosts, rerun `cfn-init` for the appropriate logical resource, then rerun the Ansible command from that host's user data.
- Debug provisioning in CloudFormation **Events**, then `/var/log/cloud-init-output.log` and `/var/log/cfn-init.log` on the host. Debug CI in Jenkins and the CodeBuild log group. A webhook registration failure can indicate that the connection is pending or its GitHub App lacks webhook access to the fork.
- This configuration provisions a single application host serving HTTP, a Jenkins host, two encrypted 20 GiB volumes, two public IPv4 addresses, ECR storage, logs and on-demand CodeBuild runs. EC2, public IPs and storage can incur charges while idle. For teardown, delete the dedicated stack after preserving any logs or ECR images you need. Its repository is emptied at deletion. The pre-existing VPC, subnet, GitHub fork and connection have independent lifecycles.

## Reproduce local checks

```bash
python3 ops/cloud/template.py > /tmp/abode-template.json
cmp /tmp/abode-template.json ops/cloudformation.json
cfn-lint --regions ap-south-1 --template ops/cloudformation.json
ansible-playbook --syntax-check -i localhost, ops/host/configure.yml
for file in ops/cloud/*.sh ops/host/*.sh; do bash -n "$file" || exit 1; done
```

The source HTTP checker can also run against a local static server or a running application container using `python3 ops/test/http_check.py http://127.0.0.1:8080 .`.

[AWS CodeBuild GitHub App connection](https://docs.aws.amazon.com/codebuild/latest/userguide/connections-github-app.html) · [CodeBuild push filters](https://docs.aws.amazon.com/codebuild/latest/userguide/github-webhook.html) · [Jenkins CLI](https://www.jenkins.io/doc/book/managing/cli/)
