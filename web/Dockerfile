FROM nginx:1.27-alpine
COPY default.conf.template /etc/nginx/templates/default.conf.template
COPY site /usr/share/nginx/html
# only GIT_COMMIT is filled into the template; nginx's own $variables stay untouched
ENV NGINX_ENVSUBST_FILTER=GIT_COMMIT
LABEL site=techdeal
ARG GIT_COMMIT=dev
ENV GIT_COMMIT=$GIT_COMMIT
