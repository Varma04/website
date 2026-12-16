pipeline {
    agent none
    options { skipDefaultCheckout(); timestamps(); buildDiscarder(logRotator(numToKeepStr: '100')) }
    parameters {
        string(name: 'Revision')
        string(name: 'RefName')
    }
    stages {
        stage('Job1 - build') {
            steps {
                script {
                    def run = build job: 'Job1-build', parameters: [string(name: 'Revision', value: params.Revision)]
                    env.TESTED_DIGEST = run.description
                    if (!(env.TESTED_DIGEST ==~ /sha256:[0-9a-f]{64}/)) { error('Build returned no image digest') }
                }
            }
        }
        stage('Job2 - test') {
            steps {
                build job: 'Job2-test', parameters: [
                    string(name: 'Revision', value: params.Revision), string(name: 'Digest', value: env.TESTED_DIGEST)
                ]
            }
        }
        stage('Job3 - prod') {
            when { expression { params.RefName == 'refs/heads/master' } }
            steps {
                build job: 'Job3-prod', parameters: [
                    string(name: 'Revision', value: params.Revision), string(name: 'Digest', value: env.TESTED_DIGEST)
                ]
            }
        }
    }
}
