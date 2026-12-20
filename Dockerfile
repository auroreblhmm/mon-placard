FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py process_item.py outfit_engine.py ./
COPY static/ ./static/

# Pré-télécharge u2netp pendant le build pour un démarrage instantané
RUN python -c "from rembg import new_session; new_session('u2netp')"

EXPOSE 7860
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
