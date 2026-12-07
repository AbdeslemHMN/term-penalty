FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY engine/ engine/
COPY ui/ ui/
COPY modes/ modes/
COPY main.py .

EXPOSE 2222

ENTRYPOINT ["python3", "main.py", "host", "--host", "0.0.0.0", "--port", "2222"]
