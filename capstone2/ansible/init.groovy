import hudson.model.*
import hudson.security.*
import jenkins.model.Jenkins
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition
def j = Jenkins.get()
def location = jenkins.model.JenkinsLocationConfiguration.get()
location.setUrl("http://127.0.0.1:8080/")
location.save()
def auth = new File('/pipeline/auth').text.trim().split(':', 2)
def realm = new HudsonPrivateSecurityRealm(false)
if (User.getById(auth[0],false)==null) realm.createAccount(auth[0],auth[1])
j.setSecurityRealm(realm)
def acl = new FullControlOnceLoggedInAuthorizationStrategy()
acl.setAllowAnonymousRead(false)
j.setAuthorizationStrategy(acl)
j.setSlaveAgentPort(-1)
j.setNumExecutors(1)
def job = j.getItem('Analytics') ?: j.createProject(WorkflowJob,'Analytics')
job.setDefinition(new CpsFlowDefinition(new File('/pipeline/Jenkinsfile').text,true))
job.removeProperty(ParametersDefinitionProperty)
job.addProperty(new ParametersDefinitionProperty(['REVISION','IMAGE_REF'].collect { new StringParameterDefinition(it,'') }))
job.save()
j.save()
