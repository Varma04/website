# Analytics Pvt Ltd | DevOps Capstone II

The [delivery runbook](capstone2/README.md) covers the Docker Hub pipeline, Kubernetes deployment, monthly release policy and AWS infrastructure lifecycle for [hshar/website](https://github.com/hshar/website).

| Stage | Implementation |
| --- | --- |
| Source control | Feature branches → develop → reviewed pull request → master |
| Every push | [GitHub Actions](.github/workflows/analytics.yml) builds the [custom Docker image](capstone2/Dockerfile) and compares the served HTML and image with the originals |
| AWS | [Terraform](capstone2/terraform/main.tf) creates four EC2 workers. [Ansible](capstone2/ansible/site.yml) installs the services |
| Master | [CodeBuild](capstone2/ci/master.sh) validates the commit and image digest, then starts [Jenkins](capstone2/Jenkinsfile) |
| Acceptance | [Kubernetes](capstone2/k8s/site.yaml) runs two replicas on distinct nodes using the immutable Docker Hub digest |
| Production | [Date check](capstone2/ansible/rollout.sh) permits deployment on the 25th in India time. NodePort 30008 serves the application inside the security group |

[Workflow history](https://github.com/Varma04/website/actions/workflows/analytics.yml) · [Pull request](https://github.com/Varma04/website/pull/2) · [Release boundary tests](capstone2/tests/test_delivery.py)

## Previous assignment

The Abode project is retired. Its original implementation remains available in [the archived commit](https://github.com/Varma04/website/tree/d59b962d69466c0f67b178e4aa2ada7911738f59). The root-level Dockerfile and Jenkinsfile belong to that earlier project. Use the files under capstone2 for Analytics.
