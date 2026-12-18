# Analytics Pvt Ltd | Capstone II

The [upstream application](https://github.com/hshar/website) consists of index.html and images/github3.jpg. The delivery configuration lives in this directory. The active workflow is [analytics.yml](../.github/workflows/analytics.yml).

## Delivery path

1. Branch from develop and merge through a pull request. Run the custom [Docker build](Dockerfile) on every branch and tag push. The HTTP test compares both files against the committed bytes.
2. Merge develop into master. GitHub publishes a SHA-tagged candidate to the public Docker Hub repository analytics-website. It passes the immutable digest and a short-lived GitHub identity token to the AWS endpoint. A master push starts CodeBuild even if Hub publication fails. Deployment requires a valid image.
3. CodeBuild rebuilds and checks the exact commit, validates the revision label on the published digest, and requests the local [Jenkins pipeline](Jenkinsfile) on Worker1 through AWS Systems Manager.
4. Jenkins checks the master tip. It deploys the digest to acceptance and compares both files through the NodePort. The production stage runs only on calendar day 25 in Asia/Kolkata. A second date check runs just before production apply. A scheduled run at 04:35 UTC on the 25th covers months without a push that day. Scheduling requires an active workflow, a valid Docker Hub credential and available workers.
5. The same image digest is used in both namespaces. Production owns port 30008. Acceptance demonstrates port 30008 before the first release, then uses 30009 when production needs 30008. Kubernetes reserves ports across namespaces. Anti-affinity places the two replicas on different nodes.

## AWS layout

| Host | Configuration |
| --- | --- |
| Worker1 | Java 21, Docker, Jenkins LTS, Pipeline, kubectl |
| Worker2 | Docker and K3s server |
| Worker3 | Java 21, Docker and K3s agent |
| Worker4 | Docker and K3s agent |

[Terraform](terraform/main.tf) manages four instances, the key pair, and the security group. The default VPC and public subnet supply outbound access. Inbound access is restricted to cluster members. Systems Manager tunnels carry Ansible SSH traffic. Jenkins listens on 127.0.0.1. The [playbook](ansible/site.yml) sets up all four hosts and creates a Kubernetes service account scoped to the two delivery namespaces.

## Reproduce in Mumbai

Run these commands from capstone2 with an authenticated AWS CLI and Python 3. The AWS account needs permission for IAM roles, the bootstrap stack and EC2 workloads. Review the template before installing it.

~~~bash
export AWS_DEFAULT_REGION=ap-south-1
python3 ci/bootstrap.py > /tmp/analytics-bootstrap.json
aws cloudformation deploy --stack-name analytics-c2 --capabilities CAPABILITY_IAM \
  --template-file /tmp/analytics-bootstrap.json
aws cloudformation describe-stacks --stack-name analytics-c2 --query 'Stacks[0].Outputs'
~~~

CloudFormation provides the automation service identities, private Terraform backend, two CodeBuild projects and signed dispatch endpoint. Set ENDPOINT in the workflow to the new PushUrl. For a different fork, change the owner, repository and numeric repository ID in the workflow, dispatcher, bootstrap, CodeBuild and Jenkins scripts. Use a public Docker Hub repository named analytics-website. Keep DOCKERHUB_USERNAME and DOCKERHUB_TOKEN in GitHub Actions secrets only.

Select an Ubuntu 24.04 x86_64 AMI from Canonical, the default VPC and a subnet with an internet gateway. Supply VPC, SUBNET and AMI as shell variables.

~~~bash
run_infra() {
  python3 ci/submit.py "$1" "$VPC" "$SUBNET" "$AMI" 90 > /tmp/analytics-spec.json
  aws codebuild start-build --project-name analytics-c2-terraform \
    --buildspec-override file:///tmp/analytics-spec.json --query 'build.id'
}
run_infra apply
~~~

Wait for a successful Terraform and Ansible run before merging. Use run_infra configure to retry provisioning on the same fleet. The lab termination timer starts at first boot. A persistent installation requires a reviewed change to the lifetime argument and an ongoing EC2 budget. Back up state and manage lifecycle separately for a persistent installation.

## Verify

Run python3 capstone2/tests/test_delivery.py from the repository root. The date tests are offline and never invoke the live cluster. From an SSM shell on Worker2 run:

~~~bash
sudo kubectl get nodes -o wide
sudo kubectl -n acceptance get deployment,service,pods -o wide
sudo kubectl -n production get deployment,service,pods -o wide
curl -fsS http://127.0.0.1:30008/
~~~

For a release rollback on an allowed date, revert the affected master commit through a reviewed pull request and redeploy the tested digest. If acceptance fails, investigate its pods and events before attempting another promotion.

## Stop the lab

Disable scheduled delivery during downtime. Run run_infra destroy with the same inputs and wait for Terraform success. Verify the EC2 instances are terminated and the security group and key pair are gone. Preserve the backend until Terraform has finished. Delete the bootstrap stack and empty and delete only its retained StateBucket after confirming the resources are gone. Revoke the dedicated Docker Hub credential after the exercise. Never commit state, private keys, login tokens or kubeconfigs.
