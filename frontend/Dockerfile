FROM nginx:1.31-alpine@sha256:25a0ee122bb000ec1286aa01f6dd34c8e01fb1a2c730e723398c513093cdc2c8
# Set EKI_PUBLIC_HOST when running this proxy and mount its certificate and ACME webroot.
# nginx's template entrypoint substitutes only the hostname, preserving nginx variables.
ENV NGINX_ENVSUBST_FILTER=^EKI_PUBLIC_HOST$
COPY nginx.conf /etc/nginx/templates/default.conf.template
RUN sed -i 's/EKI_PUBLIC_HOST/${EKI_PUBLIC_HOST}/g' /etc/nginx/templates/default.conf.template
EXPOSE 80 443
