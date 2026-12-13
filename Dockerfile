FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN grep -v '^rapidocr' requirements.txt > /tmp/deps.txt \
 && pip install --no-cache-dir -r /tmp/deps.txt \
 && pip install --no-cache-dir --no-deps "$(grep '^rapidocr' requirements.txt)"
COPY synphotohelper.py .

ENV PYTHONUNBUFFERED=1 STATE_PATH=/data/state.db
VOLUME /data
CMD ["python", "synphotohelper.py"]
