FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["gunicorn", "-k", "gthread", "--threads", "4", "--timeout", "120", "wsgi:app", "-b", "0.0.0.0:5000"]
