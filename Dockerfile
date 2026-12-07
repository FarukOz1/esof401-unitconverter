FROM python:3.13-slim-bookworm

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_HOST=0.0.0.0

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app.py tracing.py ./
COPY templates/ templates/

USER 10001
EXPOSE 8000
CMD ["python", "app.py"]
