FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY server.py teknik.py temel.py ./
# Cloud Run PORT değişkenini verir (genelde 8080)
CMD ["sh", "-c", "python server.py --http --stateless --host 0.0.0.0 --port ${PORT:-8080}"]
