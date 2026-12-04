FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 ffmpeg imagemagick chromium ca-certificates fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && printf '#!/bin/sh\nexec convert "$@"\n' > /usr/local/bin/magick \
    && chmod +x /usr/local/bin/magick
WORKDIR /app
RUN npm install --prefix /opt/studio --omit=dev --no-audit --no-fund playwright-core@1.50.1
COPY --chown=node:node index.html ./
COPY --chown=node:node source ./source
COPY --chown=node:node banners ./banners
ENV HOST=0.0.0.0 PORT=8765 STUDIO_DATA_DIR=/data \
    STUDIO_PLAYWRIGHT=/opt/studio/node_modules/playwright-core \
    STUDIO_NODE=/usr/local/bin/node STUDIO_CHROME=/usr/bin/chromium PYTHONUNBUFFERED=1
RUN mkdir /data && chown node:node /data
USER node
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=4)"
CMD ["python3", "source/server.py"]
