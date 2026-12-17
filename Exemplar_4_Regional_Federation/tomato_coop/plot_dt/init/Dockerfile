# Dockerfile for the Ditto initialisation container of the tomato plot DTs
# Runs a bash script once to create the policy and the four plot things
# on the Eclipse Ditto Gateway via its REST API.
FROM alpine:3.19
RUN apk add --no-cache curl bash
COPY init.sh /app/init.sh
RUN chmod +x /app/init.sh
CMD ["bash", "/app/init.sh"]
