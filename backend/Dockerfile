FROM debian:bookworm-slim

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      ca-certificates \
      libreoffice-writer \
      python3-pip \
      python3 \
      python3-uno \
      zip \
      unzip && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN python3 -m pip install --break-system-packages --no-cache-dir -r requirements.txt

COPY src ./src

ENV PORT=8080

EXPOSE 8080

CMD ["python3", "src/server.py"]
