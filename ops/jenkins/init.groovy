import hudson.model.*
import hudson.security.*
import jenkins.model.Jenkins
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition

def j = Jenkins.get()
def location = jenkins.model.JenkinsLocationConfiguration.get()
location.setUrl('http://127.0.0.1:8080/')
location.save()
def auth = new File('/run/abode/auth').text.trim().split(':', 2)
def realm = new HudsonPrivateSecurityRealm(false)
if (User.getById(auth[0], false) == null) { realm.createAccount(auth[0], auth[1]) }
j.setSecurityRealm(realm)
def access = new FullControlOnceLoggedInAuthorizationStrategy()
access.setAllowAnonymousRead(false)
j.setAuthorizationStrategy(access)
j.setNumExecutors(4)
j.setSlaveAgentPort(-1)
def jobs = [
    'Abode': ['Jenkinsfile', ['RefName', 'Revision']],
    'Job1-build': ['Job1-build.groovy', ['Revision']],
    'Job2-test': ['Job2-test.groovy', ['Revision', 'Digest']],
    'Job3-prod': ['Job3-prod.groovy', ['Revision', 'Digest']]
]
jobs.each { name, spec ->
    def job = j.getItem(name) ?: j.createProject(WorkflowJob, name)
    job.setDefinition(new CpsFlowDefinition(new File('/opt/abode/' + spec[0]).text, true))
    job.removeProperty(ParametersDefinitionProperty)
    job.addProperty(new ParametersDefinitionProperty(spec[1].collect { new StringParameterDefinition(it, '') }))
    job.setBuildDiscarder(new hudson.tasks.LogRotator(-1, 100, -1, -1))
    job.save()
}
j.save()
