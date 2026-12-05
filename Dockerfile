# === Stage 1: build the C++ entry point ===
FROM ubuntu:22.04 AS builder
RUN apt-get update && apt-get install -y g++ make
WORKDIR /src
COPY src/cada1031_final.cpp .
RUN g++ -std=c++17 -O2 cada1031_final.cpp -o cada1031_final

# === Stage 2: runtime with CUDA ===
FROM nvidia/cuda:12.2.0-runtime-ubuntu22.04
RUN apt-get update && apt-get install -y python3 python3-pip libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip3 install -r /tmp/requirements.txt

WORKDIR /app
COPY --from=builder /src/cada1031_final /app/cada1031_final
COPY src/ /app/src/
COPY models/final.pth /app/models/final.pth
RUN chmod +x /app/cada1031_final

ENTRYPOINT ["./cada1031_final"]
