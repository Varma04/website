"""Generate the on-demand build and private S3 origin. Enable webhooks once GitHub approves."""
import json
from pathlib import Path

base = Path(__file__).resolve().parent
jenkins = base.parent / "jenkins"
files = {name: (base / name).read_text() for name in ["Dockerfile", "task.sh", "provision.yml"]}
files["Jenkinsfile"] = (base.parents[1] / "Jenkinsfile").read_text()
files["init.groovy"] = (jenkins / "init.groovy").read_text()
for job in ["Job1-build", "Job2-test", "Job3-prod"]:
    files[job + ".groovy"] = (jenkins / (job + ".groovy")).read_text().replace(
        "python3 /opt/abode/worker.py", "bash /opt/abode/task.sh")
embedded = "\n".join(f"cat > /opt/abode/{k} <<'ABODE_END'\n{v}\nABODE_END" for k,v in files.items())
script = (base / "run.sh").read_text().replace("# EMBED_TRUSTED_FILES", embedded)
spec = {"version": "0.2", "env": {"shell": "bash", "exported-variables":
        ["SOURCE_SHA", "SOURCE_REF", "VERIFIED_SHA", "RELEASED_SHA"]},
        "phases": {"build": {"commands": [script]}}}
resources = {}
ref = lambda n: {"Ref": n}
sub = lambda v: {"Fn::Sub": v}
attr = lambda n,k: {"Fn::GetAtt": [n,k]}


def add(name, kind, **props):
    resources[name] = {"Type": "AWS::" + kind, "Properties": props}
    return ref(name)


def allow(actions, target):
    return {"Effect": "Allow", "Action": actions, "Resource": target}


bucket = add("Site", "S3::Bucket", PublicAccessBlockConfiguration={
    "BlockPublicAcls": True, "BlockPublicPolicy": True, "IgnorePublicAcls": True, "RestrictPublicBuckets": True},
    OwnershipControls={"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]},
    BucketEncryption={"ServerSideEncryptionConfiguration": [{"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
resources["Site"].update(DeletionPolicy="Retain", UpdateReplacePolicy="Retain")
oac = add("OriginAccess", "CloudFront::OriginAccessControl", OriginAccessControlConfig={
    "Name": sub("${AWS::StackName}-${AWS::Region}-site"), "SigningBehavior": "always",
    "SigningProtocol": "sigv4", "OriginAccessControlOriginType": "s3"})
cdn = add("Website", "CloudFront::Distribution", DistributionConfig={
    "Enabled": True, "Comment": "Abode website", "DefaultRootObject": "index.html",
    "HttpVersion": "http2", "IPV6Enabled": True, "PriceClass": "PriceClass_200",
    "Origins": [{"Id": "site", "DomainName": attr("Site", "RegionalDomainName"),
                 "OriginAccessControlId": oac, "S3OriginConfig": {"OriginAccessIdentity": ""}}],
    "DefaultCacheBehavior": {"TargetOriginId": "site", "ViewerProtocolPolicy": "redirect-to-https",
        "AllowedMethods": ["GET", "HEAD"], "Compress": True,
        "CachePolicyId": "658327ea-f89d-4fab-a63d-7e88639e58f6"}})
objects = [sub("${Site.Arn}/" + k) for k in ["index.html", "images/github3.jpg"]]
add("ReadPolicy", "S3::BucketPolicy", Bucket=bucket, PolicyDocument={"Version": "2012-10-17", "Statement": [
    {**allow("s3:GetObject", objects), "Principal": {"Service": "cloudfront.amazonaws.com"},
     "Condition": {"StringEquals": {"AWS:SourceArn": sub("arn:${AWS::Partition}:cloudfront::${AWS::AccountId}:distribution/${Website}")}}},
    {"Sid": "SecureOnly", "Effect": "Deny", "Action": "s3:*", "Principal": "*",
     "Resource": [attr("Site","Arn"), sub("${Site.Arn}/*")], "Condition": {"Bool": {"aws:SecureTransport": "false"}}}]})
logs = add("Logs", "Logs::LogGroup", RetentionInDays=3)
params = {}


def project(name, role, suffix, prod):
    policies = [allow(["logs:CreateLogStream","logs:PutLogEvents"], attr("Logs","Arn"))]
    if prod:
        policies.append(allow("s3:PutObject", objects))
    config = {"Type": "NO_SOURCE", "BuildSpec": json.dumps(spec)}
    extra = {}
    add(role, "IAM::Role", AssumeRolePolicyDocument={"Version": "2012-10-17", "Statement": [
        {"Effect":"Allow", "Action":"sts:AssumeRole","Principal":{"Service":"codebuild.amazonaws.com"},
         "Condition":{"StringEquals":{"aws:SourceAccount":ref("AWS::AccountId")},
                      "ArnEquals":{"aws:SourceArn":sub("arn:${AWS::Partition}:codebuild:${AWS::Region}:${AWS::AccountId}:project/${AWS::StackName}-"+suffix)}}}]},
        Policies=[{"PolicyName":"JobAccess","PolicyDocument":{"Version":"2012-10-17","Statement":policies}}])
    add(name, "CodeBuild::Project", Name=sub("${AWS::StackName}-"+suffix), ServiceRole=attr(role,"Arn"),
        Description="Abode website Jenkins build and HTTP checks" + (" with master publication" if prod else ""),
        TimeoutInMinutes=15, QueuedTimeoutInMinutes=15, ConcurrentBuildLimit=1,
        Environment={"Type":"LINUX_CONTAINER","ComputeType":"BUILD_GENERAL1_SMALL",
                     "Image":"aws/codebuild/standard:7.0","PrivilegedMode":True,
                     "EnvironmentVariables":[{"Name":"SITE_BUCKET","Value":bucket}] if prod else []},
        Source=config, Artifacts={"Type":"NO_ARTIFACTS"},
        LogsConfig={"CloudWatchLogs":{"Status":"ENABLED","GroupName":logs,"StreamName":name},
                    "S3Logs":{"Status":"DISABLED"}}, **extra)


project("Check", "BuildRole", "check", False)
project("Release", "ReleaseRole", "release", True)
api = add("Endpoint", "ApiGatewayV2::Api", Name=sub("${AWS::StackName}-push"), ProtocolType="HTTP")
authorizer = add("OIDC", "ApiGatewayV2::Authorizer", ApiId=api, AuthorizerType="JWT", Name="GitHub",
    IdentitySource=["$request.header.Authorization"],
    JwtConfiguration={"Audience":["abode-website-1491587178"], "Issuer":"https://token.actions.githubusercontent.com"})
dispatch_role = add("TriggerRole", "IAM::Role", AssumeRolePolicyDocument={"Version":"2012-10-17","Statement":[
    {"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]},
    Policies=[{"PolicyName":"SubmitPush","PolicyDocument":{"Version":"2012-10-17","Statement":[
        allow(["codebuild:StartBuild","codebuild:BatchGetBuilds"],[attr("Check","Arn"),attr("Release","Arn")])]}}])
fn = add("Dispatch","Lambda::Function", Runtime="python3.13", Role=attr("TriggerRole","Arn"), Handler="index.handler",
         Code={"ZipFile":(base/"trigger.py").read_text()}, Timeout=15, MemorySize=128,
         Environment={"Variables":{"TEST":ref("Check"),"PROD":ref("Release")}})
integration = add("Submit", "ApiGatewayV2::Integration", ApiId=api, IntegrationType="AWS_PROXY",
                  IntegrationUri=attr("Dispatch","Arn"), PayloadFormatVersion="2.0")
route = add("PushRoute", "ApiGatewayV2::Route", ApiId=api, AuthorizationType="JWT", AuthorizerId=authorizer,
            RouteKey="POST /push", Target=sub("integrations/${Submit}"))
add("PushStage", "ApiGatewayV2::Stage", ApiId=api, StageName="$default", AutoDeploy=True,
    DefaultRouteSettings={"ThrottlingBurstLimit":5,"ThrottlingRateLimit":1})
add("Invoke","Lambda::Permission",Action="lambda:InvokeFunction",FunctionName=fn,Principal="apigateway.amazonaws.com",
    SourceArn=sub("arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${Endpoint}/*/POST/push"))

template = {"AWSTemplateFormatVersion":"2010-09-09","Description":"Abode on-demand Jenkins, CodeBuild and HTTPS website",
            "Parameters":params,"Resources":resources,"Outputs":{"PushUrl":{"Value":sub("${Endpoint.ApiEndpoint}/push")},"Project":{"Value":ref("Check")},
            "ReleaseProject":{"Value":ref("Release")},"WebsiteUrl":{"Value":sub("https://${Website.DomainName}/")}}}
if __name__ == "__main__":
    print(json.dumps(template, separators=(",",":")))
