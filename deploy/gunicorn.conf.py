"""gunicorn sozlamasi: `venv/bin/gunicorn -c deploy/gunicorn.conf.py config.wsgi`.

Port va worker soni muhit o'zgaruvchisidan (systemd `Environment=`, deploy/edu.service), standart — 127.0.0.1:8096, 3 worker.
"""
import multiprocessing
import os

bind = os.environ.get("GUNICORN_BIND", "127.0.0.1:8096")
workers = int(os.environ.get("GUNICORN_WORKERS", min(multiprocessing.cpu_count() * 2 + 1, 5)))
timeout = 120               # Excel eksport, PDF sertifikatlar, katta fayl yuklash
graceful_timeout = 30
max_requests = 1000         # xotira o'sib ketmasin
max_requests_jitter = 100
forwarded_allow_ips = "*"   # X-Forwarded-Proto ni proksidan qabul qiladi (bind faqat 127.0.0.1 bo'lsa xavfsiz)
accesslog = "-"
errorlog = "-"
