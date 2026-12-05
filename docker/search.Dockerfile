# Photo search (plan section 21): the run records and robot photos, and CLIP image vectors in a local Qdrant.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/ws/src/vlm_nav MISSION_STORE=/data MODEL_CACHE=/opt/clip
RUN pip install --no-cache-dir numpy==2.5.5 onnxruntime==1.32.0 fastembed==0.9.1 qdrant-client==1.20.0
# The image model is part of the image, so the service runs without a network.
RUN python -c "from fastembed import ImageEmbedding; ImageEmbedding(model_name='Qdrant/clip-ViT-B-32-vision', cache_dir='/opt/clip')"
ENV HF_HUB_OFFLINE=1
COPY src/vlm_nav/vlm_nav/ /ws/src/vlm_nav/vlm_nav/
COPY LICENSE NOTICE /ws/
WORKDIR /ws
CMD ["python", "-m", "vlm_nav.photosearch", "sync", "--watch", "30"]
