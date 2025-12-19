# Dockerfile
# Builds a small container that runs the MQTT light advertiser script on start.

FROM python:3.12-slim

# Prevent Python from writing .pyc files and buffer output
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependency
RUN pip install --no-cache-dir paho-mqtt

# Copy your script into the image
# Rename your python file locally to: mqtt_light.py (or change this line)
COPY mqtt-bbb-relay.py /app/mqtt_light.py

# Run the script when the container starts
CMD ["python", "/app/mqtt_light.py"]