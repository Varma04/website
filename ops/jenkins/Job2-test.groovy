node {
    timeout(time: 40, unit: 'MINUTES') {
        sh 'python3 /opt/abode/worker.py test'
    }
}
