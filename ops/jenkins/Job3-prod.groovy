node {
    timeout(time: 20, unit: 'MINUTES') {
        sh 'python3 /opt/abode/worker.py prod'
    }
}
