FROM python:3.12-slim

WORKDIR /app

COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

COPY . .

CMD ["gunicorn", "-k", "gthread", "--threads", "4", "--timeout", "120", "wsgi:app", "-b", "0.0.0.0:5000"]
