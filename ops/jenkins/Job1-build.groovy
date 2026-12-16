node {
    timeout(time: 40, unit: 'MINUTES') {
        currentBuild.description = sh(script: 'python3 /opt/abode/worker.py build', returnStdout: true).trim()
    }
}
