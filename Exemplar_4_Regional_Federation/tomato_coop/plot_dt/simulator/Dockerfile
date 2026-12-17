# Dockerfile for the simulated camera of a tomato plot
# Runs simulator_service.py, which takes stored leaf images and pushes
# them into the Eclipse Ditto thing of the plot.
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/
CMD ["python", "simulator_service.py"]
