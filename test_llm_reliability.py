from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from llm_reliability import (ModelPacer, ProviderRateLimited, retry_after,
                             rate_limit_http, error_metadata, RATE_LIMIT_DETAIL)
from backend_quality import install_quality


class Clock:
    now = 0.0
    def __init__(self):
        self.sleeps = []
    def clock(self):
        return self.now
    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class ProviderError(Exception):
    def __init__(self, status=429, retry=None):
        self.status_code = status
        self.response = SimpleNamespace(headers={} if retry is None else {'retry-after': retry})


def setup_pacer(**options):
    clock = Clock()
    settings = dict(interval=2.1, retries=2, wait_budget=15, clock=clock.clock,
                    sleep=clock.sleep, jitter=lambda: 0)
    settings.update(options)
    return ModelPacer(**settings), clock


def test_immediate_success():
    p, c = setup_pacer()
    create = Mock(return_value='answer')
    assert p.call(create, model='demo') == 'answer'
    create.assert_called_once_with(model='demo')
    assert c.sleeps == []


def test_spacing_between_calls():
    p, c = setup_pacer()
    p.call(lambda: 1)
    p.call(lambda: 2)
    assert c.sleeps == [2.1]


def test_recover_with_retry_after():
    p, c = setup_pacer()
    fn = Mock(side_effect=[ProviderError(retry='5'), 'ok'])
    assert p.call(fn, model='demo') == 'ok'
    assert c.sleeps == [5]
    assert fn.call_count == 2
    assert fn.call_args_list[0] == fn.call_args_list[1]


def test_exponential_backoff():
    p, c = setup_pacer(interval=0)
    fn = Mock(side_effect=[ProviderError(), ProviderError(), 'ok'])
    assert p.call(fn) == 'ok'
    assert c.sleeps == [1, 2]


def test_retry_exhaustion():
    p, c = setup_pacer(interval=0)
    fn = Mock(side_effect=ProviderError())
    with pytest.raises(ProviderRateLimited) as exc:
        p.call(fn)
    assert fn.call_count == 3
    assert exc.value.seconds == 4
    assert c.sleeps == [1, 2]


def test_long_retry_after_fails_without_sleep():
    p, c = setup_pacer()
    fn = Mock(side_effect=ProviderError(retry='60'))
    with pytest.raises(ProviderRateLimited) as exc:
        p.call(fn)
    assert exc.value.seconds == 60
    assert fn.call_count == 1 and c.sleeps == []


def test_shared_cooldown_blocks_new_call():
    p, c = setup_pacer()
    with pytest.raises(ProviderRateLimited):
        p.call(Mock(side_effect=ProviderError(retry='60')))
    fn = Mock()
    with pytest.raises(ProviderRateLimited):
        p.call(fn)
    fn.assert_not_called()
    assert c.sleeps == []
    c.now = 60
    assert p.call(lambda: 'ok') == 'ok'


def test_cumulative_wait_budget():
    p, c = setup_pacer(interval=0, wait_budget=5)
    fn = Mock(side_effect=ProviderError(retry='4'))
    with pytest.raises(ProviderRateLimited):
        p.call(fn)
    assert fn.call_count == 2 and c.sleeps == [4]


@pytest.mark.parametrize('status', [400, 401, 403, 500])
def test_non_rate_limit_not_retried(status):
    p, c = setup_pacer()
    fn = Mock(side_effect=ProviderError(status))
    with pytest.raises(ProviderError):
        p.call(fn)
    assert fn.call_count == 1 and not c.sleeps


@pytest.mark.parametrize('value,expected', [('2.5', 2.5), ('-2', 0), ('nan', None), ('inf', None), ('invalid', None), (None, None)])
def test_retry_header(value, expected):
    assert retry_after(ProviderError(retry=value)) == expected


def test_rate_limit_http_response():
    app = FastAPI()
    @app.get('/limited')
    def limited():
        raise rate_limit_http(23)
    install_quality(app, lambda: None)
    with TestClient(app) as client:
        r = client.get('/limited')
    assert r.status_code == 503
    assert r.headers['Retry-After'] == '23'
    assert r.json()['detail'] == RATE_LIMIT_DETAIL
    assert r.json()['code'] == 'provider_rate_limited'
    assert r.json()['request_id'] == r.headers['X-Request-ID']
    assert error_metadata(r)['retry_after_seconds'] == 23


def test_diagnostics_do_not_copy_raw_error():
    r = SimpleNamespace(status_code=502, headers={}, json=lambda: {'detail':'secret', 'code':'secret'})
    assert error_metadata(r) == {'status':502, 'code':'http_502', 'request_id':None}


def test_diagnostics_handles_unhashable_code():
    r = SimpleNamespace(status_code=502, headers={}, json=lambda: {'code': []})
    assert error_metadata(r)['code'] == 'http_502'
