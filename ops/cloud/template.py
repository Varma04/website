"""Render a self-contained CloudFormation template with trusted pipeline files embedded."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
resources = {}


def read(path):
    return (ROOT / path).read_text()


def ref(name):
    return {"Ref": name}


def sub(value):
    return {"Fn::Sub": value}


def attr(name, key):
    return {"Fn::GetAtt": [name, key]}


def resource(name, kind, **properties):
    resources[name] = {"Type": "AWS::" + kind, "Properties": properties}
    return ref(name)


def allow(actions, target):
    return {"Effect": "Allow", "Action": actions, "Resource": target}


def role(name, service, statements, managed=()):
    return resource(name, "IAM::Role", AssumeRolePolicyDocument={
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": service},
                                                "Action": "sts:AssumeRole"}]},
        ManagedPolicyArns=list(managed), Policies=[{"PolicyName": "Lifecycle", "PolicyDocument": {
            "Version": "2012-10-17", "Statement": statements}}])


def document(name, params, command):
    return resource(name, "SSM::Document", DocumentType="Command", UpdateMethod="NewVersion",
                    Content={"schemaVersion": "2.2", "description": name,
                             "parameters": {k: {"type": "String", "allowedPattern": v,
                                                "interpolationType": "ENV_VAR"} for k, v in params.items()},
                             "mainSteps": [{"name": "Run", "action": "aws:runShellScript",
                                            "inputs": {"timeoutSeconds": "850", "runCommand": [command]}}]})


repository = resource("Images", "ECR::Repository", ImageTagMutability="IMMUTABLE",
                      ImageScanningConfiguration={"ScanOnPush": True}, EmptyOnDelete=True)
uri = attr("Images", "RepositoryUri")
ecr = attr("Images", "Arn")
git_url = sub("https://github.com/${GitHubRepository}.git")
connection = ref("GitHubConnectionArn")
logs = resource("Logs", "Logs::LogGroup", RetentionInDays=14)
log_grant = allow(["logs:CreateLogStream", "logs:PutLogEvents"], attr("Logs", "Arn"))
source_grant = allow(["codeconnections:GetConnection", "codeconnections:GetConnectionToken",
                      "codeconnections:UseConnection"], connection)
token = allow("ecr:GetAuthorizationToken", "*")
pull = allow(["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"], ecr)
push = allow(["ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload",
              "ecr:PutImage", "ecr:DescribeImages"], ecr)
ssm_core = [sub("arn:${AWS::Partition}:iam::aws:policy/AmazonSSMManagedInstanceCore")]
role("BuildRole", "codebuild.amazonaws.com", [log_grant, source_grant, token, pull, push])
role("TestRole", "codebuild.amazonaws.com", [log_grant, source_grant, token, pull])


def project(name, role_name, script, variables, webhook=False, exports=()):
    env = {"shell": "bash"}
    if exports:
        env["exported-variables"] = list(exports)
    spec = {"version": "0.2", "env": env, "phases": {"build": {"commands": [script]}}}
    cfg = dict(ServiceRole=attr(role_name, "Arn"), TimeoutInMinutes=30, QueuedTimeoutInMinutes=10,
               Artifacts={"Type": "NO_ARTIFACTS"},
               Source={"Type": "GITHUB", "Location": git_url, "GitCloneDepth": 0,
                       "Auth": {"Type": "CODECONNECTIONS", "Resource": connection},
                       "BuildSpec": json.dumps(spec), "ReportBuildStatus": False},
               Environment={"Type": "LINUX_CONTAINER", "Image": "aws/codebuild/standard:7.0",
                            "ComputeType": "BUILD_GENERAL1_SMALL", "PrivilegedMode": not webhook,
                            "EnvironmentVariables": [{"Name": k, "Value": v} for k, v in variables.items()]},
               LogsConfig={"CloudWatchLogs": {"Status": "ENABLED", "GroupName": logs, "StreamName": name}})
    if webhook:
        cfg["Triggers"] = {"Webhook": True, "FilterGroups": [[{"Type": "EVENT", "Pattern": "PUSH"},
                            {"Type": "HEAD_REF", "Pattern": "^refs/(heads|tags)/.+$"}]]}
    return resource(name, "CodeBuild::Project", **cfg)


build = project("Build", "BuildRole", read("ops/cloud/build.sh"), {"REPOSITORY_URI": uri}, exports=["DIGEST"])
test = project("Test", "TestRole", read("ops/cloud/test.sh").replace("__HTTP_CHECK__", read("ops/test/http_check.py")),
               {"REPOSITORY_URI": uri})
sha = "^[0-9a-f]{40}$"
dispatch_doc = document("Enqueue", {"RefName": "^refs/(heads|tags)/.+$", "Revision": sha},
                        'exec /opt/abode/enqueue.sh "$SSM_RefName" "$SSM_Revision"')
release_doc = document("Release", {"Revision": sha, "Digest": "^sha256:[0-9a-f]{64}$"},
                       'exec /opt/abode/release.sh "$SSM_Revision" "$SSM_Digest"')


def command_grant(doc, host):
    return allow("ssm:SendCommand", [sub("arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:document/${" + doc + "}"),
                                    sub("arn:${AWS::Partition}:ec2:${AWS::Region}:${AWS::AccountId}:instance/${" + host + "}")])

role("ProductionRole", "ec2.amazonaws.com", [token, pull], ssm_core)
role("ControllerRole", "ec2.amazonaws.com",
     [allow(["codebuild:StartBuild", "codebuild:BatchGetBuilds"], [attr("Build", "Arn"), attr("Test", "Arn")]),
      command_grant("Release", "Production"), allow("ssm:ListCommandInvocations", "*")], ssm_core)
role("DispatchRole", "codebuild.amazonaws.com",
     [log_grant, source_grant, command_grant("Enqueue", "Controller"), allow("ssm:GetCommandInvocation", "*")])

sg_common = {"VpcId": ref("Vpc"), "SecurityGroupEgress": [{"IpProtocol": "-1", "CidrIp": "0.0.0.0/0"}]}
resource("ControllerGroup", "EC2::SecurityGroup", GroupDescription="Local Jenkins via Session Manager", **sg_common)
resource("AppGroup", "EC2::SecurityGroup", GroupDescription="Website client access", SecurityGroupIngress=[
    {"IpProtocol": "tcp", "FromPort": 80, "ToPort": 80, "CidrIp": ref("WebsiteClientCidr")}], **sg_common)


def host(name, mode, size, group, files):
    profile = resource(name + "Profile", "IAM::InstanceProfile", Roles=[ref(name + "Role")])
    metadata_files = {"/opt/abode/configure.yml": {"content": read("ops/host/configure.yml"), "mode": "000644"}}
    for file, value in files.items():
        metadata_files["/opt/abode/" + file] = {"content": value, "mode": "000755" if file.endswith(".sh") else "000644"}
    startup = """#!/bin/bash
set -Eeuo pipefail
signal() { /opt/aws/bin/cfn-signal -e "$?" --stack '${AWS::StackName}' --resource RES --region '${AWS::Region}'; }
trap signal EXIT
dnf install -y ansible-core aws-cfn-bootstrap
/opt/aws/bin/cfn-init --stack '${AWS::StackName}' --resource RES --region '${AWS::Region}'
ansible-playbook -i localhost, /opt/abode/configure.yml -e host_role=MODE -e target_region='${AWS::Region}'
""".replace("RES", name).replace("MODE", mode)
    launch = resource(name + "Launch", "EC2::LaunchTemplate", LaunchTemplateData={
        "MetadataOptions": {"HttpTokens": "required", "HttpEndpoint": "enabled", "HttpPutResponseHopLimit": 1},
        "BlockDeviceMappings": [{"DeviceName": "/dev/xvda", "Ebs": {"VolumeSize": 20, "VolumeType": "gp3",
                                                                     "DeleteOnTermination": True, "Encrypted": True}}]})
    resource(name, "EC2::Instance", InstanceType=size, ImageId=ref("Ami"), IamInstanceProfile=profile,
             LaunchTemplate={"LaunchTemplateId": launch, "Version": attr(name + "Launch", "LatestVersionNumber")},
             NetworkInterfaces=[{"DeviceIndex": "0", "SubnetId": ref("Subnet"), "GroupSet": [ref(group)],
                                 "AssociatePublicIpAddress": True}],
             Tags=[{"Key": "Name", "Value": sub("${AWS::StackName}-" + mode)}],
             UserData={"Fn::Base64": sub(startup)})
    resources[name]["CreationPolicy"] = {"ResourceSignal": {"Timeout": "PT35M"}}
    resources[name]["Metadata"] = {"AWS::CloudFormation::Init": {"config": {"files": metadata_files}}}


host("Production", "production", "t3.micro", "AppGroup", {
    "site.env": sub("AWS_DEFAULT_REGION='${AWS::Region}'\nexport AWS_DEFAULT_REGION\n"
                    "REPOSITORY_URI='${Images.RepositoryUri}'\nGIT_URL='https://github.com/${GitHubRepository}.git'\n"),
    "release.sh": read("ops/host/release.sh")})
controller_files = {file: read("ops/jenkins/" + file) for file in (
    "init.groovy", "worker.py", "controller.Dockerfile", "Job1-build.groovy", "Job2-test.groovy", "Job3-prod.groovy")}
controller_files.update({"Jenkinsfile": read("Jenkinsfile"), "enqueue.sh": read("ops/host/enqueue.sh"),
                         "config.json": sub(json.dumps({"Build": "${Build}", "Test": "${Test}",
                                                        "Production": "${Production}", "ReleaseDocument": "${Release}"}))})
host("Controller", "controller", "t3.medium", "ControllerGroup", controller_files)
dispatch = project("PushTrigger", "DispatchRole", read("ops/cloud/dispatch.sh"),
                   {"DOCUMENT": dispatch_doc, "CONTROLLER": ref("Controller")}, webhook=True)

parameters = {
    "GitHubRepository": {"Type": "String", "AllowedPattern": "[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
                         "Description": "Public fork you control, in owner/repo format"},
    "GitHubConnectionArn": {"Type": "String", "AllowedPattern": "arn:aws:codeconnections:[a-z0-9-]+:[0-9]{12}:connection/[A-Za-z0-9-]+",
                            "Description": "Available AWS CodeConnections GitHub App connection for the fork"},
    "Vpc": {"Type": "AWS::EC2::VPC::Id"},
    "Subnet": {"Type": "AWS::EC2::Subnet::Id", "Description": "Public subnet in the selected VPC with an Internet Gateway route"},
    "WebsiteClientCidr": {"Type": "String", "Description": "IPv4 CIDR allowed to view the HTTP website, such as your public IPv4/32"},
    "Ami": {"Type": "AWS::SSM::Parameter::Value<AWS::EC2::Image::Id>",
            "Default": "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"}}
outputs = {"Website": {"Value": sub("http://${Production.PublicIp}/")}, "ControllerId": {"Value": ref("Controller")},
           "ProductionId": {"Value": ref("Production")}, "WebhookProject": {"Value": dispatch},
           "BuildProject": {"Value": build}, "TestProject": {"Value": test}}
template = {"AWSTemplateFormatVersion": "2010-09-09", "Description": "Abode website Jenkins and CodeBuild lifecycle",
            "Parameters": parameters, "Resources": resources, "Outputs": outputs}
if __name__ == "__main__":
    print(json.dumps(template, separators=(",", ":")))
