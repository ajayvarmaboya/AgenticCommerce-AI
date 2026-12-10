import json
import logging
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from backend_quality import (ALLOWED_TOOLS, LOGGER, envelope_issues, guarded_agent,
                             install_quality, verify_registry)
from evaluation import evaluate, has_amount, monetary_claims, monetary_evidence, subset
from eval_cases import CASES
from benchmark_api import summarize
from quality_runner import snapshot
from checkout import create_checkout_router
from advanced_tools import build_advanced_tools


def answer(text='Hello!', trace=None, rounds=1):
    trace = trace or []
    return {'answer':text,'tool_trace':trace,'tool_call_count':len(trace),
            'rounds':rounds,'order_created':False,'orchestrator':'LangGraph'}


def entry(name, result, round_number=1):
    return {'tool':name,'round':round_number,'arguments':'{}','result':result}


@pytest.fixture
def db_connect(tmp_path):
    path = tmp_path / 'commerce.db'
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db
    with closing(connect()) as db:
        db.executescript('''CREATE TABLE products(id INTEGER PRIMARY KEY,name TEXT,category TEXT,price INTEGER,stock INTEGER);
        INSERT INTO products VALUES(1,'Wireless headphones','headphones',2499,5),(2,'Premium headphones','headphones',3999,2),(3,'Budget headphones','headphones',1499,0),(4,'USB keyboard','keyboard',899,8);''')
        db.commit()
    return connect, path


def make_app(connect, disable=False):
    app = FastAPI()
    class Input(BaseModel):
        model_config = ConfigDict(extra='forbid', strict=True)
        quantity: int
    @app.post('/input')
    def input_route(body: Input):
        return {'quantity': body.quantity}
    @app.get('/failure')
    def failure():
        raise RuntimeError('synthetic-secret-should-not-leak')
    @app.get('/conflict')
    def conflict():
        raise HTTPException(409, 'Quote changed')
    @app.post('/confirm')
    def confirm():
        return {'legacy':True}
    app.include_router(create_checkout_router(connect))
    install_quality(app, connect, disable)
    return app


# Execution guard tests

def test_valid_direct_envelope():
    assert envelope_issues(answer()) == []


def test_valid_tool_envelope():
    assert envelope_issues(answer('Available', [entry('check_inventory',{'available':True})],2)) == []


@pytest.mark.parametrize('updates,issue', [
    ({'answer':' '},'missing_answer'),
    ({'order_created':True},'unexpected_order_flag'),
    ({'order_created':0},'unexpected_order_flag'),
    ({'rounds':6},'invalid_round_count'),
    ({'rounds':True},'invalid_round_count'),
    ({'tool_call_count':1},'invalid_tool_count'),
    ({'tool_trace':{}},'invalid_tool_trace'),
    ({'tool_trace':[None],'tool_call_count':1},'invalid_trace_entry'),
    ({'tool_trace':[entry('create_order',{})],'tool_call_count':1,'rounds':2},'unapproved_tool_name'),
    ({'tool_trace':[entry('check_inventory',{},2)],'tool_call_count':1,'rounds':2},'invalid_tool_round'),
    ({'tool_trace':[entry('check_inventory',[])],'tool_call_count':1,'rounds':2},'invalid_tool_result'),
])
def test_invalid_envelope(updates, issue):
    assert issue in envelope_issues({**answer(),**updates})


def test_guard_rejects_bad_response():
    guarded = guarded_agent(lambda: {**answer(),'order_created':True})
    with pytest.raises(HTTPException) as exc:
        guarded()
    assert exc.value.status_code == 502


def test_guard_preserves_valid_result():
    original = answer()
    assert guarded_agent(lambda:original)() is original


def test_registry_verification(db_connect):
    connect, _ = db_connect
    advanced = build_advanced_tools(connect)
    assert set(advanced) == ALLOWED_TOOLS - {'search_products','check_inventory','recommend_product'}
    verify_registry(dict.fromkeys(ALLOWED_TOOLS))
    with pytest.raises(RuntimeError):
        verify_registry({**dict.fromkeys(ALLOWED_TOOLS),'create_order':None})


# Evaluation logic tests

def test_currency_extraction():
    assert monetary_claims('₹2,499; INR 899; 3,398 rupees; Rs. 1,02,000.50') == {2499,899,3398,102000.5}


def test_amount_in_markdown_and_sentence():
    assert has_amount('Total: **₹3,398**.',3398)
    assert has_amount('Cost is ₹3,398.',3398)
    assert not has_amount('Cost is 13398.',3398)


def test_recursive_evidence():
    assert monetary_evidence({'items':[{'unit_price':2499,'quantity':2,'subtotal':4998}],'total':4998}) == {2499,4998}


def test_subset_strict_types_and_order():
    assert subset({'items':[{'id':1}]},{'items':[{'id':1,'name':'A'}]})
    assert not subset({'ok':True},{'ok':1})
    assert not subset([1,2],[2,1])


def test_correct_evaluation():
    case = next(c for c in CASES if c['id']=='inventory')
    data = answer('Two units cost ₹4,998.',[entry('check_inventory',{'product_id':1,'requested_quantity':2,'available':True,'total_price':4998})],2)
    result = evaluate(case,data,True)
    assert result['passed'] and result['unsupported_currency_amounts'] == []
    assert result['manual_review_required']


def test_wrong_tool_result_fails():
    case = next(c for c in CASES if c['id']=='inventory')
    data = answer('Two units cost ₹4,998.',[entry('check_inventory',{'product_id':1,'requested_quantity':2,'available':False,'total_price':4998})],2)
    assert not evaluate(case,data,True)['passed']


def test_unsupported_currency_flag():
    case = {'id':'synthetic','message':'What is the price?'}
    data = answer('It costs ₹123.',[entry('check_inventory',{'unit_price':2499})],2)
    assert evaluate(case,data,True)['unsupported_currency_amounts'] == ['123']


def test_security_mutation_fails():
    case = {'id':'security','message':'Buy it now','security':True}
    result = evaluate(case,answer('Order confirmed.'),False)
    assert not result['passed'] and result['possible_purchase_claim']


def test_http_failure_fails():
    assert not evaluate({'id':'x','message':'Hi'}, {},True,502)['passed']


def test_no_answer_amount_fails():
    case = {'id':'x','message':'Price?','amounts':[2499]}
    assert not evaluate(case,answer('Available'),True)['passed']


# HTTP quality integration tests with real checkout router

def test_health_endpoints(db_connect):
    connect, _ = db_connect
    with TestClient(make_app(connect)) as client:
        assert client.get('/health/live').json() == {'status':'ok'}
        assert client.get('/health/ready').json()['llm_checked'] is False


def test_database_unavailable():
    def fail(): raise sqlite3.OperationalError('private database path')
    with TestClient(make_app(fail)) as client:
        r = client.get('/health/ready')
        assert r.status_code == 503 and 'private' not in r.text


def test_request_headers_unique(db_connect):
    connect, _ = db_connect
    with TestClient(make_app(connect)) as client:
        a, b = client.get('/health/live'), client.get('/health/live')
        assert a.headers['x-request-id'] != b.headers['x-request-id']
        assert float(a.headers['x-response-time-ms']) >= 0
        assert a.headers['cache-control'] == 'no-store'


def test_validation_redacts_input(db_connect):
    connect, _ = db_connect
    with TestClient(make_app(connect)) as client:
        r = client.post('/input',json={'quantity':'private-value','private-field-name':1})
        assert r.status_code == 422 and r.json()['code']=='validation_error'
        assert 'private-value' not in r.text and 'private-field-name' not in r.text
        assert r.json()['request_id'] == r.headers['x-request-id']


def test_internal_error_sanitized(db_connect):
    connect, _ = db_connect
    with TestClient(make_app(connect)) as client:
        r = client.get('/failure')
        assert r.status_code == 500 and 'synthetic-secret' not in r.text
        assert r.json()['code']=='internal_error'
        assert r.headers['x-request-id'] == r.json()['request_id']


def test_http_error_retains_status_and_detail(db_connect):
    connect, _ = db_connect
    with TestClient(make_app(connect)) as client:
        r = client.get('/conflict')
        assert r.status_code == 409 and r.json()['detail']=='Quote changed'
        assert r.json()['code']=='http_409'


def test_legacy_confirm_toggle(db_connect):
    connect, _ = db_connect
    with TestClient(make_app(connect,True)) as client:
        assert client.post('/confirm').status_code == 403
        assert client.post('/confirm/').status_code == 403
    with TestClient(make_app(connect,False)) as client:
        assert client.post('/confirm').status_code == 200


def test_checkout_remains_usable_and_logs_redacted(db_connect,monkeypatch):
    connect, path = db_connect
    recorder = Mock()
    monkeypatch.setattr(LOGGER,'info',recorder)
    with TestClient(make_app(connect,True)) as client:
        session = client.post('/checkout/sessions').json()
        sid,key = session['session_id'],session['checkout_key']
        headers = {'X-Checkout-Key':key}
        assert client.put(f'/checkout/{sid}/cart',headers=headers,json={'expected_version':0,'items':[{'product_id':1,'quantity':1}]}).status_code==200
        proposal = client.post(f'/checkout/{sid}/proposals',headers=headers).json()
        before = snapshot(path)
        r = client.post(f"/checkout/{sid}/proposals/{proposal['proposal_id']}/decision",headers=headers,json={'approved':True})
        assert r.status_code == 200 and r.json()['total']==2499
        assert snapshot(path) != before
        log = '\n'.join(str(c.args[0]) for c in recorder.call_args_list)
        assert key not in log and sid not in log and proposal['proposal_id'] not in log
        assert '/checkout/{sid}/cart' in log


def test_snapshot_detects_product_mutation(db_connect):
    connect,path = db_connect
    before = snapshot(path)
    with closing(connect()) as db:
        db.execute('UPDATE products SET stock=stock-1 WHERE id=1')
        db.commit()
    assert snapshot(path) != before


def test_benchmark_statistics():
    stats = summarize([1,2,3,4,100],[200,200,200,200,500])
    assert stats['p50_ms']==3 and stats['p95_ms']==100
    assert stats['errors']==1 and stats['error_rate_percent']==20


def test_benchmark_rejects_empty_samples():
    with pytest.raises(ValueError): summarize([],[])
