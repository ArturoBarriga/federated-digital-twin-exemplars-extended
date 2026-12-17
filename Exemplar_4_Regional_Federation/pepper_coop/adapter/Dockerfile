# Dockerfile for the adapter of the pepper cooperative (REST server)
# Runs adapter.py as an HTTP server between the cooperative DT and its plot DTs.
# The cooperative DT invokes the AAS alert operation of each plot on the adapter,
# which writes the alert into the NGSI-LD entity of the plot. The plot DTs
# send their notifications to /notification, and the adapter invokes the
# notify_outbreak operation of the AAS of the cooperative DT.
FROM python:3.11-slim
RUN pip install requests==2.31.0 --no-cache-dir
WORKDIR /app
COPY adapter.py .
CMD ["python", "-u", "adapter.py"]
