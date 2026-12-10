"""Bounded per-model-call retry and process-local pacing (no commerce writes)."""
import logging
import math
import random
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

RATE_LIMIT_DETAIL = 'AI provider rate limited; try again later'
logger = logging.getLogger(__name__)


def retry_after(error):
    headers = getattr(getattr(error, 'response', None), 'headers', {}) or {}
    value = headers.get('retry-after')
    if value is None:
        return None
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            seconds = (date - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


def is_rate_limit(error):
    return getattr(error, 'status_code', None) == 429


class ProviderRateLimited(Exception):
    def __init__(self, seconds=None):
        super().__init__(RATE_LIMIT_DETAIL)
        self.seconds = seconds


class ModelPacer:
    def __init__(self, interval=2.1, retries=2, wait_budget=15.0,
                 clock=time.monotonic, sleep=time.sleep, jitter=random.random):
        self.interval = interval
        self.retries = retries
        self.wait_budget = wait_budget
        self.clock, self.sleep, self.jitter = clock, sleep, jitter
        self.next_start = 0.0
        self.lock = threading.Lock()

    def call(self, create, **kwargs):
        # Budget covers intentional waiting, not network inference time.
        remaining = self.wait_budget
        for attempt in range(self.retries + 1):
            with self.lock:
                delay = max(0.0, self.next_start - self.clock())
                if delay > remaining:
                    raise ProviderRateLimited(math.ceil(delay))
                if delay:
                    self.sleep(delay)
                    remaining -= delay
                self.next_start = self.clock() + self.interval
            try:
                return create(**kwargs)
            except Exception as exc:
                if not is_rate_limit(exc):
                    raise
                suggested = retry_after(exc)
                delay = max(2 ** attempt + self.jitter(), suggested or 0.0)
                with self.lock:
                    self.next_start = max(self.next_start, self.clock() + delay)
                logger.warning('Provider rate limited; attempt=%d', attempt + 1)
                if attempt == self.retries or delay > remaining:
                    raise ProviderRateLimited(math.ceil(delay)) from exc


PACER = ModelPacer()


def complete(client, **kwargs):
    # Only real SDK clients are paced; injected test doubles remain deterministic.
    from groq import Groq
    create = client.chat.completions.create
    if isinstance(client, Groq):
        return PACER.call(create, **kwargs)
    return create(**kwargs)


def rate_limit_http(seconds=None):
    from fastapi import HTTPException
    headers = {'Retry-After': str(max(1, math.ceil(seconds)))} if seconds is not None else None
    return HTTPException(503, RATE_LIMIT_DETAIL, headers=headers)


def error_metadata(response, data=None):
    """Allowlisted diagnostics only; never copy provider bodies or user input."""
    if data is None:
        try:
            data = response.json()
        except ValueError:
            data = {}
    code = data.get('code') if isinstance(data, dict) else None
    allowed = {'provider_rate_limited', 'internal_error', 'validation_error'}
    if not isinstance(code, str) or (code not in allowed and code != f'http_{response.status_code}'):
        code = f'http_{response.status_code}'
    result = {'status': response.status_code, 'code': code,
              'request_id': response.headers.get('X-Request-ID')}
    retry = response.headers.get('Retry-After', '')
    if retry.isascii() and retry.isdecimal() and len(retry) <= 10:
        result['retry_after_seconds'] = int(retry)
    return result
