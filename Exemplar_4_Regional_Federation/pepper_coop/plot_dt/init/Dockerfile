# Dockerfile for the NGSI-LD initialisation container of the pepper plot DTs
# Runs a bash script once to create the three plot entities on the
# FIWARE Orion-LD context broker via its REST API.
FROM alpine:3.19
RUN apk add --no-cache curl bash
COPY init.sh /app/init.sh
RUN chmod +x /app/init.sh
CMD ["bash", "/app/init.sh"]
