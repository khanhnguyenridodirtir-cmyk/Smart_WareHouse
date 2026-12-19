FROM python:3.10-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DASHBOARD_HOST=0.0.0.0 \
    DASHBOARD_PORT=8000

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Pre-train default AI models into image
RUN python -m scripts.train_ai_model

EXPOSE 8000

# Ensure AI models exist even when ./data is mounted from host, then start Gateway
CMD ["sh", "-c", "if [ ! -f data/models/mold_classifier.pkl ]; then python -m scripts.train_ai_model; fi && exec python -m app.main"]
