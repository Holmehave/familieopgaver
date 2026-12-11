FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/app/data/familie.sqlite3
RUN mkdir /app/data && chown 10001:10001 /app/data
COPY app.py style.css ./
COPY pwa/ ./pwa/
USER 10001:10001
EXPOSE 8080
CMD ["python", "app.py"]
