# Dockerfile for the simulated sensors of a pepper plot
# Runs simulator_service.py, which generates sensor readings and pushes
# them into the NGSI-LD entity of the plot (FIWARE Orion-LD).
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/
CMD ["python", "simulator_service.py"]
