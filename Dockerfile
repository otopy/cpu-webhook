FROM python:3.9-alpine

RUN pip install --upgrade pip

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY webhook.py .

CMD ["python", "webhook.py"]