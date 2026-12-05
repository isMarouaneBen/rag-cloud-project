FROM nginx:1.31-alpine@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae
# Set EKI_PUBLIC_HOST when running this proxy and mount its certificate and ACME webroot.
# nginx's template entrypoint substitutes only the hostname, preserving nginx variables.
ENV NGINX_ENVSUBST_FILTER=^EKI_PUBLIC_HOST$
COPY nginx.conf /etc/nginx/templates/default.conf.template
RUN sed -i 's/EKI_PUBLIC_HOST/${EKI_PUBLIC_HOST}/g' /etc/nginx/templates/default.conf.template
EXPOSE 80 443
