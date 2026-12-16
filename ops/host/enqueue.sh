#!/bin/bash
set -euo pipefail
[[ "$2" =~ ^[0-9a-f]{40}$ ]]
git check-ref-format "$1"
java_cli=(docker exec abode-jenkins java -jar /opt/abode/cli.jar -s http://127.0.0.1:8080/ -auth @/run/abode/auth)
"${java_cli[@]}" build Abode -p "RefName=$1" -p "Revision=$2"
