FROM jenkins/jenkins:lts-jdk21
USER root
ARG KUBE
RUN set -eu; url="https://dl.k8s.io/release/$KUBE/bin/linux/amd64/kubectl"; \
    curl --retry 4 -fsSL "$url" -o /usr/local/bin/kubectl; \
    echo "$(curl -fsSL "$url.sha256")  /usr/local/bin/kubectl" | sha256sum -c -; \
    chmod 755 /usr/local/bin/kubectl
USER jenkins
COPY --chown=jenkins:jenkins init.groovy /usr/share/jenkins/ref/init.groovy.d/analytics.groovy.override
RUN jenkins-plugin-cli --plugins workflow-aggregator
