# Rice plot DT logic - Flask-based business-logic container
#   - Forwards the measurements of the plot to its CEP engine
#   - Schedules the assessments of the plot and reacts to the alerts of the cooperative DT
#   - Reads from / writes to the AAS of the plot (Eclipse BaSyx)
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/
EXPOSE 5000
CMD ["python", "app.py"]
