FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-ara chromium fonts-noto-core fonts-noto-naskh-arabic fonts-kacst && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV NAFES_DATA=/data NAFES_SECURE_COOKIE=1 NODE_ROLE=central
VOLUME /data
EXPOSE 8080
CMD ["gunicorn","-w","2","--threads","4","-b","0.0.0.0:8080","nafes.wsgi:app"]
