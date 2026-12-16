FROM jenkins/jenkins:lts-jdk21
COPY --chown=jenkins:jenkins init.groovy /usr/share/jenkins/ref/init.groovy.d/abode.groovy.override
RUN jenkins-plugin-cli --plugins workflow-aggregator timestamper
