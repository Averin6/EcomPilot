FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 TZ=Asia/Shanghai
WORKDIR /srv/ecompilot
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 ep
COPY requirements-container.txt .
RUN pip install --no-cache-dir -r requirements-container.txt
COPY *.py *.html ./
COPY backend/ backend/
COPY cases/ cases/
COPY Agents/ Agents/
USER ep
EXPOSE 8766
CMD ["python", "app.py"]
