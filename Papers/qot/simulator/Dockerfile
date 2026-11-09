FROM python:3.11-slim

WORKDIR /app

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PBR_VERSION=3.0.2.dev1

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    python3-dev \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install GNPy from local repository
COPY gnpy/oopt-gnpy /app/gnpy/oopt-gnpy
RUN PBR_VERSION=3.0.2.dev1 pip install --no-cache-dir --no-deps -e /app/gnpy/oopt-gnpy

COPY . .

EXPOSE 5000

CMD ["python", "app/main.py"]
