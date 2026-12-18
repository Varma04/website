import os, re, json, hashlib, boto3
cb=boto3.client('codebuild')
def handler(event, context):
    c=event['requestContext']['authorizer']['jwt']['claims']
    repo='Varma04/website'
    sha=c.get('sha','')
    if (c.get('repository')!=repo or str(c.get('repository_id'))!='1491587178'
        or c.get('workflow_ref')!=repo+'/.github/workflows/analytics.yml@refs/heads/master'
        or c.get('ref')!='refs/heads/master' or c.get('event_name') not in ['push','schedule','workflow_dispatch']
        or not re.fullmatch('[0-9a-f]{40}',sha)):
        return {'statusCode':403,'body':'invalid workflow'}
    p=os.environ['PROJECT']
    q=event.get('queryStringParameters') or {}
    image=q.get('image','')
    if image and not re.fullmatch('docker[.]io/[a-z0-9_-]+/analytics-website@sha256:[a-f0-9]{64}',image):
        return {'statusCode':400,'body':'invalid digest'}
    if 'id' in q:
        if not re.fullmatch(re.escape(p)+':[a-f0-9-]{36}',q['id']):
            return {'statusCode':403,'body':'invalid id'}
        b=cb.batch_get_builds(ids=[q['id']])['builds'][0]
        if not any(x['name']=='REVISION' and x['value']==sha for x in b['environment']['environmentVariables']):
            return {'statusCode':403,'body':'incorrect revision'}
        return {'statusCode':200,'body':b['buildStatus']}
    token=hashlib.sha256((str(c['run_id'])+':'+str(c['run_attempt'])).encode()).hexdigest()
    build=cb.start_build(projectName=p,idempotencyToken=token,environmentVariablesOverride=[
        {'name':k,'type':'PLAINTEXT','value':v} for k,v in [('REVISION',sha),('IMAGE_REF',image or 'none'),('EVENT',c['event_name'])]])['build']
    return {'statusCode':202,'body':json.dumps({'id':build['id']})}
