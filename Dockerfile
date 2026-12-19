FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 HOST=0.0.0.0 PORT=8080
WORKDIR /app

# Yalnız standart kitabxana istifadə olunur, əlavə paket quraşdırılmır.
COPY app.py assistant.py llm.py starter.py hp_client.py service.py accounts.json ./
COPY web ./web
COPY kb/jsonl ./kb/jsonl

RUN useradd -m appuser
USER appuser

EXPOSE 8080
CMD ["python", "app.py"]
