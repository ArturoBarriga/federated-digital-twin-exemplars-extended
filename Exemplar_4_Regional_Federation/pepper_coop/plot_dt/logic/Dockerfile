# Pepper plot DT logic - Flask-based business-logic container
#   - Schedules the assessments of the plot and reacts to the alerts of the cooperative DT
#   - Reads from / writes to the NGSI-LD entity of the plot (FIWARE Orion-LD)
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/
EXPOSE 5000
CMD ["python", "app.py"]
