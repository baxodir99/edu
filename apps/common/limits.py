"""Urinishlar hisoblagichi (login, SMS, IIV so'rovlari) — keshda.

Har bir "scope" — (kalit, [(oyna_soniya, limit), ...]). hit() barcha oynalarda
sanaydi, wait() limitga yetgan oynaning qolgan vaqtini qaytaradi.
"""
import time

from django.core.cache import cache

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR


def _bucket(key, window, now):
    start = int(now // window) * window
    return f"limit:{key}:{window}:{start}", start + window


def hit(scopes, now=None):
    now = now or time.time()
    for key, windows in scopes:
        for window, _ in windows:
            name, _end = _bucket(key, window, now)
            cache.add(name, 0, timeout=window)
            try:
                cache.incr(name)
            except ValueError:  # kalit shu orada o'chib ketdi
                cache.set(name, 1, timeout=window)


def wait(scopes, now=None):
    """Limitga yetgan bo'lsa — kutish soniyasi, aks holda None."""
    now = now or time.time()
    waits = []
    for key, windows in scopes:
        for window, limit in windows:
            name, end = _bucket(key, window, now)
            if (cache.get(name) or 0) >= limit:
                waits.append(int(end - now) + 1)
    return max(waits) if waits else None


def reset(scopes, now=None):
    now = now or time.time()
    for key, windows in scopes:
        for window, _ in windows:
            cache.delete(_bucket(key, window, now)[0])


def client_ip(request):
    """Nginx ortida X-Forwarded-For ning birinchi qiymati — haqiqiy IP."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")
