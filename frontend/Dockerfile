FROM nginx:1.27-alpine
# Set EKI_PUBLIC_HOST when running this proxy and mount its certificate and ACME webroot.
# nginx's template entrypoint substitutes only the hostname, preserving nginx variables.
ENV NGINX_ENVSUBST_FILTER=^EKI_PUBLIC_HOST$
COPY nginx.conf /etc/nginx/templates/default.conf.template
RUN sed -i 's/EKI_PUBLIC_HOST/${EKI_PUBLIC_HOST}/g' /etc/nginx/templates/default.conf.template
EXPOSE 80 443
