FROM hshar/webapp@sha256:3c7cbcab1a26c01410dcc9cbc57252b50d9ed2f31a2dc24e3f066c61b88e839b
WORKDIR /var/www/html
RUN find /var/www/html -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
COPY . /var/www/html/
EXPOSE 80
CMD ["apachectl", "-D", "FOREGROUND"]
