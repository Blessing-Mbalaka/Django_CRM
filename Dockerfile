FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DJANGO_SETTINGS_MODULE=jbs_crm.settings.production
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-production.txt requirements-rag.txt ./
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements-production.txt
RUN groupadd --gid 10001 sme && useradd --uid 10001 --gid sme --create-home sme
COPY --chown=sme:sme . .
RUN mkdir -p /app/staticfiles /app/.company-backups /home/sme/.cache && chown -R sme:sme /app/staticfiles /app/.company-backups /home/sme/.cache
USER sme
EXPOSE 8000
CMD ["gunicorn", "jbs_crm.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "2", "--timeout", "120", "--access-logfile", "-", "--access-logformat", "%(h)s %(m)s %(s)s %(L)s", "--error-logfile", "-"]
