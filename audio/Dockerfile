# Audio container: Whisper speech to text. CPU by default; AUDIO_DEVICE=cuda uses the GPU (compose.gpu.yaml).
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY audio/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY audio/app.py /app/app.py
# The CUDA libraries come from the pip wheels above; the loader must see them for AUDIO_DEVICE=cuda.
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/site-packages/nvidia/cudnn/lib
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8090/health').status==200 else 1)"
CMD ["python", "-c", "import app; app.create_app(app.WhisperEngine()).run(host='127.0.0.1', port=8090)"]
