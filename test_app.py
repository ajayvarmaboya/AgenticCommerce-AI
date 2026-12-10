import pytest
from fastapi.testclient import TestClient

import app

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(app,'DB',str(tmp_path/'test.db'))
    return TestClient(app.app)

def proposal(c,qty=1):
    return c.post('/search',json={'category':'headphones','budget':3000,'quantity':qty}).json()

def test_budget_and_stock(client):
    r=proposal(client); assert [p['id'] for p in r['products']]==[1]

def test_no_match(client):
    assert client.post('/search',json={'category':'headphones','budget':100}).json()['products']==[]

def test_confirmation_required(client):
    assert client.post('/confirm',json={'token':proposal(client)['proposal']['token']}).status_code==400

def test_order_and_replay(client):
    t=proposal(client)['proposal']['token']; body={'token':t,'confirmed':True}
    assert client.post('/confirm',json=body).json()['total']==2499
    assert client.post('/confirm',json=body).status_code==409
    assert proposal(client)['products'][0]['stock']==4

def test_stale_stock(client):
    a=proposal(client,5)['proposal']['token']; b=proposal(client,5)['proposal']['token']
    assert client.post('/confirm',json={'token':a,'confirmed':True}).status_code==200
    assert client.post('/confirm',json={'token':b,'confirmed':True}).status_code==409

def test_mock_model(client,monkeypatch):
    monkeypatch.setattr(app,'plan',lambda _: {'category':'headphones','budget':3000,'quantity':1})
    assert client.post('/chat',json={'message':'headphones under 3000'}).json()['products'][0]['id']==1

def test_invalid_quantity(client):
    assert client.post('/search',json={'category':'headphones','budget':3000,'quantity':0}).status_code==422

def test_clarify(client,monkeypatch):
    monkeypatch.setattr(app,'plan',lambda _: {'clarify':'What budget?'})
    assert client.post('/chat',json={'message':'headphones'}).json()['clarification']=='What budget?'
