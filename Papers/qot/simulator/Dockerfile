FROM python:3.11-slim

WORKDIR /app

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    python3-dev \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install GNPy directly from the local cloned repo (official editable install)
COPY gnpy/oopt-gnpy /app/gnpy/oopt-gnpy
RUN git config --global --add safe.directory /app/gnpy/oopt-gnpy \
    && cd /app/gnpy/oopt-gnpy \
    && pip install --no-cache-dir --editable . \
    && python -c "import gnpy; from gnpy.tools.json_io import load_equipments_and_configs; from gnpy.topology.request import propagate_and_optimize_mode; print('GNPy installed OK')"

COPY . .

EXPOSE 5000

CMD ["python","-m", "app.main"]
