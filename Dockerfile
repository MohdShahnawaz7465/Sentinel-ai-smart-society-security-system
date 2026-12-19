FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Minimal OS dependencies for Pillow, QR decoding, and OpenCV headless
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    fastapi>=0.110.0 \
    uvicorn>=0.29.0 \
    pillow>=10.0.0 \
    numpy>=1.26.0 \
    qrcode[pil]>=7.4.2 \
    opencv-contrib-python-headless>=4.9.0 \
    python-dotenv>=1.0.0

COPY api/ ./api/
COPY assets/ ./assets/
COPY database/ ./database/
COPY gate_pass/ ./gate_pass/
COPY utils/ ./utils/

EXPOSE 8000

CMD ["uvicorn", "api.server:app", "--host", "0.0.0.0", "--port", "8000"]
