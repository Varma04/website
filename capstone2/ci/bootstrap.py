"""Create only the CodeBuild runners, trigger, state store and service identities."""
import json
from pathlib import Path
base=Path(__file__).resolve().parent
resources={}
ref=lambda n:{"Ref":n}
sub=lambda v:{"Fn::Sub":v}
attr=lambda n,k:{"Fn::GetAtt":[n,k]}
def add(name,kind,**props):
    resources[name]={"Type":"AWS::"+kind,"Properties":props}
    return ref(name)
def allow(actions,target="*",**extra):
    return {"Effect":"Allow","Action":actions,"Resource":target,**extra}
def role(name,service,policies,**opts):
    trust={"Effect":"Allow","Action":"sts:AssumeRole","Principal":{"Service":service+".amazonaws.com"}}
    if service=="codebuild":
        trust["Condition"]={"StringEquals":{"aws:SourceAccount":ref("AWS::AccountId")},"ArnEquals":{"aws:SourceArn":sub("arn:aws:codebuild:${AWS::Region}:${AWS::AccountId}:project/${AWS::StackName}-"+name.lower())}}
    if policies:
        opts["Policies"]=[{"PolicyName":"Scoped","PolicyDocument":{"Version":"2012-10-17","Statement":policies}}]
    return add(name,"IAM::Role",AssumeRolePolicyDocument={"Version":"2012-10-17","Statement":[trust]},**opts)
b=add("State","S3::Bucket",PublicAccessBlockConfiguration=dict(BlockPublicAcls=True,BlockPublicPolicy=True,IgnorePublicAcls=True,RestrictPublicBuckets=True),BucketEncryption={"ServerSideEncryptionConfiguration":[{"ServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]})
resources["State"].update(DeletionPolicy="Retain",UpdateReplacePolicy="Retain")
logs=add("Logs","Logs::LogGroup",RetentionInDays=3)
node=role("NodeRole","ec2",[],ManagedPolicyArns=["arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"])
profile=add("Profile","IAM::InstanceProfile",Roles=[node])
scoped={"StringEquals":{"ssm:resourceTag/Project":"analytics-c2"}}
inst=sub("arn:aws:ec2:${AWS::Region}:${AWS::AccountId}:instance/*")
worker={"StringEquals":{"ssm:resourceTag/Project":"analytics-c2","ssm:resourceTag/Worker":"worker1"}}
def project(name,policies,script,privileged=False):
    policies.append(allow(["logs:CreateLogStream","logs:PutLogEvents"],attr("Logs","Arn")))
    role(name,"codebuild",policies)
    spec={"version":"0.2","env":{"shell":"bash","exported-variables":["TESTED_SHA","VERIFIED_IMAGE"]},"phases":{"build":{"commands":[script]}}}
    return add(name+"Build","CodeBuild::Project",Name=sub("${AWS::StackName}-"+name.lower()),ServiceRole=attr(name,"Arn"),
        TimeoutInMinutes=25,QueuedTimeoutInMinutes=15,ConcurrentBuildLimit=1,
        Environment={"Type":"LINUX_CONTAINER","ComputeType":"BUILD_GENERAL1_SMALL","Image":"aws/codebuild/standard:7.0","PrivilegedMode":privileged,
        "EnvironmentVariables":[{"Name":"STATE_BUCKET","Value":b},{"Name":"PROFILE","Value":profile}] if name=="Terraform" else []},
        Source={"Type":"NO_SOURCE","BuildSpec":json.dumps(spec)},Artifacts={"Type":"NO_ARTIFACTS"},
        LogsConfig={"CloudWatchLogs":{"Status":"ENABLED","GroupName":logs,"StreamName":name}})
project("Terraform",[
 allow(["s3:ListBucket","s3:GetBucketLocation"],attr("State","Arn")),
 allow(["s3:GetObject","s3:PutObject","s3:DeleteObject"],sub("${State.Arn}/lab/*")),
 allow("iam:PassRole",attr("NodeRole","Arn"),Condition={"StringEquals":{"iam:PassedToService":"ec2.amazonaws.com"}}),
 allow("iam:GetInstanceProfile",attr("Profile","Arn")),
 allow(["ec2:Describe*","ssm:DescribeInstanceInformation","ssm:GetConnectionStatus"]),
 allow(["ec2:RunInstances","ec2:CreateSecurityGroup","ec2:ImportKeyPair","ec2:CreateTags"],"*",Condition={"StringEquals":{"aws:RequestedRegion":"ap-south-1"}}),
 allow(["ec2:TerminateInstances","ec2:DeleteKeyPair","ec2:DeleteSecurityGroup","ec2:AuthorizeSecurityGroupIngress","ec2:AuthorizeSecurityGroupEgress","ec2:RevokeSecurityGroupIngress","ec2:RevokeSecurityGroupEgress","ec2:ModifyInstanceAttribute","ec2:ModifyInstanceCreditSpecification","ec2:DeleteTags"],"*",Condition={"StringEquals":{"ec2:ResourceTag/Project":"analytics-c2"}}),
 allow("ssm:StartSession",inst,Condition=scoped),
 allow("ssm:StartSession",sub("arn:aws:ssm:${AWS::Region}::document/AWS-StartSSHSession")),
 allow(["ssm:TerminateSession","ssm:ResumeSession"],sub("arn:aws:ssm:${AWS::Region}:${AWS::AccountId}:session/*"))
],"echo 'Use the reviewed infrastructure buildspec via submit.py'; exit 1")
project("Master",[allow(["ec2:DescribeInstances","ssm:GetCommandInvocation"]),allow("ssm:SendCommand",inst,Condition=worker),
 allow("ssm:SendCommand",sub("arn:aws:ssm:${AWS::Region}::document/AWS-RunShellScript"))],(base/"master.sh").read_text(),True)
api=add("Endpoint","ApiGatewayV2::Api",Name="analytics-c2-push",ProtocolType="HTTP")
auth=add("OIDC","ApiGatewayV2::Authorizer",ApiId=api,AuthorizerType="JWT",Name="GitHub",IdentitySource=["$request.header.Authorization"],
 JwtConfiguration={"Audience":["analytics-c2-1491587178"],"Issuer":"https://token.actions.githubusercontent.com"})
role("Trigger","lambda",[allow(["codebuild:StartBuild","codebuild:BatchGetBuilds"],attr("MasterBuild","Arn"))])
fn=add("Dispatch","Lambda::Function",Runtime="python3.13",Role=attr("Trigger","Arn"),Handler="index.handler",
 Code={"ZipFile":(base/"dispatch.py").read_text()},Timeout=15,MemorySize=128,Environment={"Variables":{"PROJECT":ref("MasterBuild")}})
add("Submit","ApiGatewayV2::Integration",ApiId=api,IntegrationType="AWS_PROXY",IntegrationUri=attr("Dispatch","Arn"),PayloadFormatVersion="2.0")
add("Route","ApiGatewayV2::Route",ApiId=api,AuthorizationType="JWT",AuthorizerId=auth,RouteKey="POST /push",Target=sub("integrations/${Submit}"))
add("Stage","ApiGatewayV2::Stage",ApiId=api,StageName="$default",AutoDeploy=True,DefaultRouteSettings={"ThrottlingBurstLimit":5,"ThrottlingRateLimit":2})
add("Invoke","Lambda::Permission",Action="lambda:InvokeFunction",FunctionName=fn,Principal="apigateway.amazonaws.com",SourceArn=sub("arn:aws:execute-api:${AWS::Region}:${AWS::AccountId}:${Endpoint}/*/POST/push"))
print(json.dumps({"AWSTemplateFormatVersion":"2010-09-09","Resources":resources,"Outputs":{"PushUrl":{"Value":sub("${Endpoint.ApiEndpoint}/push")},"LogGroup":{"Value":logs},"StateBucket":{"Value":b}}},separators=(",",":")))
