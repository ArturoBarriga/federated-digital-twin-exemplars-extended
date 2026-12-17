# Cooperative DT logic - Flask-based business-logic container
#   - Receives the notifications of the plot DTs and the alerts of other cooperative DTs
#   - Alerts the plot DTs of its cooperative and the cooperative DTs of susceptible crops
#   - The configuration of the cooperative and the agreement are mounted as volumes
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/
EXPOSE 5000
CMD ["python", "app.py"]
