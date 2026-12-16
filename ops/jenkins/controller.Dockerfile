FROM jenkins/jenkins:lts-jdk21
USER root
RUN apt-get update && apt-get install -y --no-install-recommends awscli python3 && rm -rf /var/lib/apt/lists/*
COPY --chown=jenkins:jenkins init.groovy /usr/share/jenkins/ref/init.groovy.d/abode.groovy.override
USER jenkins
RUN jenkins-plugin-cli --plugins workflow-aggregator timestamper
