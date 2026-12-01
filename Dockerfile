FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    WISHLISTS_DATABASE_URL=sqlite:////tmp/wishlists.db

WORKDIR /srv/app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ app/

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin wishlists
USER 10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/wishlists/api/health', timeout=4)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
