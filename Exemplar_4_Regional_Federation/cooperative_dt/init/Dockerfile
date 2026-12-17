# Dockerfile for the BaSyx initialisation container of a cooperative DT
# Runs a bash script once to create the AAS shell and the submodels of the
# cooperative DT on its Eclipse BaSyx server.
FROM alpine:3.19
RUN apk add --no-cache curl bash
COPY init.sh /app/init.sh
RUN chmod +x /app/init.sh
CMD ["bash", "/app/init.sh"]
