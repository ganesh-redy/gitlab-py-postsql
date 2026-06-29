FROM python:3.9-slim

WORKDIR /app

COPY . .

RUN pip install --no-cache-dir -r requirements.txt

ENV DB_HOST="35.193.111.98" \
    DB_PORT="5432" \
    DB_USER="ganesh" 

EXPOSE 5000

CMD ["python", "-u", "app.py"]
