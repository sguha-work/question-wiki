# ---------------------------------------------------------------------------
# Dockerfile for the Question Wiki FastAPI service
# Builds a slim Python image, installs dependencies, and runs uvicorn on :8000
# ---------------------------------------------------------------------------

# Base image: official Python 3.15.3 slim variant (smaller than full python image)
FROM python:3.15.3-slim

# Set the working directory inside the container for all subsequent commands
WORKDIR /code

# Copy only the dependency list first so Docker can cache the pip layer
# when requirements.txt is unchanged between builds
COPY requirements.txt .

# Install Python packages listed in requirements.txt without keeping pip's
# download cache (--no-cache-dir) to keep the image smaller
RUN pip install --no-cache-dir -r requirements.txt

# Copy the FastAPI application package into the image at /code/app
COPY app ./app

# Document that the container listens on port 8000 (mapped in docker-compose)
EXPOSE 8001

# Start the ASGI server: load app.main:app, bind all interfaces on port 8000
# so the service is reachable from other compose services and the host
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
