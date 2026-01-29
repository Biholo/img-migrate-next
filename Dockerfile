FROM python:3.12-slim

# Minimal deps for Pillow + AVIF plugin
RUN pip install --no-cache-dir Pillow pillow-avif-plugin

WORKDIR /repo

# Copy the script into the image (you will mount the repo at runtime)
COPY img_migrate.py /repo/img_migrate.py

ENTRYPOINT ["python", "/repo/img_migrate.py"]