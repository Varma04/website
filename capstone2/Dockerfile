FROM nginxinc/nginx-unprivileged:stable-alpine
COPY index.html /usr/share/nginx/html/index.html
COPY images/ /usr/share/nginx/html/images/
USER 101
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=4s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
