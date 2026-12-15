FROM python:3.11-slim
RUN apt-get update && apt-get install -y ffmpeg curl unzip && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://deno.land | sh
ENV PATH="/root/.deno/bin:$PATH"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -U "yt-dlp[default]" fastapi uvicorn pydantic
COPY app.py .
RUN mkdir -p clips
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000}"]
