FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Asia/Tbilisi
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sources.json ./
COPY techdeal ./techdeal
LABEL site=techdeal
CMD ["python", "-m", "techdeal", "daemon"]
ARG GIT_COMMIT=dev
ENV GIT_COMMIT=$GIT_COMMIT
