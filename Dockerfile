FROM python:3.12-slim

# Don't write .pyc files, don't buffer stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first (layer cached unless requirements change)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy package source and entry point
COPY src/ ./src/
COPY main.py ./

# Install the package in editable mode so imports resolve correctly
RUN pip install --no-cache-dir --no-deps -e .

CMD ["python", "-m", "redditbot"]
