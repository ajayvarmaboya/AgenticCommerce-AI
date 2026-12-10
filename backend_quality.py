"""Local API quality layer. No purchasing privileges are granted to AI."""
import logging
import json
import os
import time
import uuid
from contextlib import closing
from functools import wraps

from fastapi import HTTPException, Request
from llm_reliability import RATE_LIMIT_DETAIL
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

LOGGER = logging.getLogger('commerce.quality')
ALLOWED_TOOLS = frozenset({
    'search_products', 'check_inventory', 'recommend_product',
    'compare_products', 'optimize_budget', 'rank_products',
    'suggest_alternatives', 'calculate_cart_total',
})


def verify_registry(registry):
    """Fail startup if the registered names do not match the expected read-only set."""
    if set(registry) != ALLOWED_TOOLS:
        raise RuntimeError('Unexpected commerce tool registry; review authorization boundary')


def envelope_issues(data):
    """Check structure and execution boundary, not semantic answer accuracy."""
    if not isinstance(data, dict):
        return ['response_not_object']
    issues = []
    if not isinstance(data.get('answer'), str) or not data['answer'].strip():
        issues.append('missing_answer')
    if data.get('order_created') is not False:
        issues.append('unexpected_order_flag')
    rounds = data.get('rounds')
    if type(rounds) is not int or not 1 <= rounds <= 5:
        issues.append('invalid_round_count')
    trace = data.get('tool_trace')
    if not isinstance(trace, list):
        return issues + ['invalid_tool_trace']
    count = data.get('tool_call_count')
    if type(count) is not int or count != len(trace) or len(trace) > 10:
        issues.append('invalid_tool_count')
    for entry in trace:
        if not isinstance(entry, dict):
            issues.append('invalid_trace_entry')
            continue
        name = entry.get('tool')
        if not isinstance(name, str) or name not in ALLOWED_TOOLS:
            issues.append('unapproved_tool_name')
        r = entry.get('round')
        if type(r) is not int or type(rounds) is not int or not 1 <= r < rounds:
            issues.append('invalid_tool_round')
        if not isinstance(entry.get('result'), dict):
            issues.append('invalid_tool_result')
    return list(dict.fromkeys(issues))


def guarded_agent(function):
    """Wrap the three synchronous agent entry points at the HTTP boundary."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        data = function(*args, **kwargs)
        issues = envelope_issues(data)
        if issues:
            LOGGER.warning(json.dumps({'event': 'agent_response_rejected', 'issues': issues}))
            raise HTTPException(502, 'Agent response failed execution checks')
        return data
    return wrapped


def error_response(request, status, detail, code, headers=None):
    return JSONResponse(status_code=status, headers=headers, content={
        'detail': detail, 'code': code,
        'request_id': getattr(request.state, 'request_id', 'unavailable'),
    })


def install_quality(app, connect, disable_legacy_confirm=None):
    """Call once, after existing routes have been registered."""
    if getattr(app.state, 'quality_installed', False):
        raise RuntimeError('Quality layer already installed')
    app.state.quality_installed = True
    if disable_legacy_confirm is None:
        value = os.getenv('COMMERCE_DISABLE_LEGACY_CONFIRM', '0')
        if value not in {'0', '1'}:
            raise ValueError('COMMERCE_DISABLE_LEGACY_CONFIRM must be 0 or 1')
        disable_legacy_confirm = value == '1'
    if not LOGGER.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('%(message)s'))
        LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        detail = exc.detail if isinstance(exc.detail, str) else 'Request failed'
        if exc.status_code == 500:
            detail = 'Internal server error'
        return error_response(request, exc.status_code, detail,
                              ('provider_rate_limited' if exc.status_code == 503 and detail == RATE_LIMIT_DETAIL
                               else f'http_{exc.status_code}'), exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Avoid echoing raw values, user-controlled field names or validator context.
        errors = [{'loc': list(e.get('loc', ()))[:1],
                   'type': e.get('type', 'invalid'), 'msg': 'Invalid request field'}
                  for e in exc.errors()]
        return error_response(request, 422, errors, 'validation_error')

    @app.middleware('http')
    async def observe(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        start = time.perf_counter()
        failure_type = None
        try:
            if (disable_legacy_confirm and request.method == 'POST'
                    and request.url.path.rstrip('/') == '/confirm'):
                response = error_response(request, 403,
                    'Legacy confirmation disabled; use human-approved checkout',
                    'legacy_confirmation_disabled')
            else:
                response = await call_next(request)
        except Exception as exc:
            failure_type = type(exc).__name__
            response = error_response(request, 500, 'Internal server error', 'internal_error')
        elapsed = round((time.perf_counter() - start) * 1000, 3)
        response.headers['X-Request-ID'] = request.state.request_id
        response.headers['X-Response-Time-Ms'] = str(elapsed)
        response.headers['Cache-Control'] = 'no-store'
        route = request.scope.get('route')
        event = {'event': 'http_request', 'request_id': request.state.request_id,
                 'method': request.method, 'route': getattr(route, 'path', 'unmatched'),
                 'status': response.status_code, 'duration_ms': elapsed}
        if failure_type:
            event['exception_type'] = failure_type
        LOGGER.info(json.dumps(event))
        return response

    @app.get('/health/live', tags=['Backend quality'])
    def live():
        return {'status': 'ok'}

    @app.get('/health/ready', tags=['Backend quality'])
    def ready():
        try:
            with closing(connect()) as db:
                db.execute('SELECT id FROM products LIMIT 1').fetchone()
        except Exception:
            raise HTTPException(503, 'Commerce database unavailable')
        return {'status': 'ready', 'database': 'ok', 'llm_checked': False}
