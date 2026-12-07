FROM python:3.11-slim-bookworm

WORKDIR /app

# System deps for Playwright + OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libxdamage1 \
    libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 \
    libglib2.0-0t64 libgl1 libgles2 \
    wget gnupg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

COPY . .

EXPOSE 8501

CMD ["streamlit", "run", "tools/app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
