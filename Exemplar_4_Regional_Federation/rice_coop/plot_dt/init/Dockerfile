# Dockerfile for the BaSyx initialisation container of the rice plot DTs
# Runs a bash script once to create the five AAS shells and their submodels
# on the Eclipse BaSyx server of the rice cooperative.
FROM alpine:3.19
RUN apk add --no-cache curl bash
COPY init.sh /app/init.sh
RUN chmod +x /app/init.sh
CMD ["bash", "/app/init.sh"]
