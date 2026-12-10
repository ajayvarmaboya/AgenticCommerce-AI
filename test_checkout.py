import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from checkout import create_checkout_router

@pytest.fixture
def env(tmp_path):
    path = tmp_path / 'commerce.db'
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db
    with closing(connect()) as db:
        db.executescript('''CREATE TABLE products(id INTEGER PRIMARY KEY,name TEXT,category TEXT,price INTEGER,stock INTEGER);
        INSERT INTO products VALUES(1,'Wireless headphones','headphones',2499,4),(2,'Premium headphones','headphones',3999,2),(4,'USB keyboard','keyboard',899,8);''')
    app = FastAPI()
    app.include_router(create_checkout_router(connect))
    return TestClient(app), connect

def start(c):
    r = c.post('/checkout/sessions'); assert r.status_code == 201
    data = r.json()
    return '/checkout/' + data['session_id'], {'X-Checkout-Key': data['checkout_key']}

def cart(c, base, h, items=None, version=0):
    return c.put(base+'/cart', headers=h, json={'expected_version':version,'items':items if items is not None else [{'product_id':1,'quantity':2},{'product_id':4,'quantity':1}]})

def proposal(c, base, h):
    r = c.post(base+'/proposals',headers=h); assert r.status_code==201, r.text
    return r.json()

def decision(c,base,h,p,approved=True):
    return c.post(base+'/proposals/'+p['proposal_id']+'/decision',headers=h,json={'approved':approved})

def stock(connect, pid=1):
    with closing(connect()) as db:
        return db.execute('SELECT stock FROM products WHERE id=?',(pid,)).fetchone()[0]

def setup(env):
    c, connect = env; b,h=start(c); assert cart(c,b,h).status_code==200
    return c,connect,b,h,proposal(c,b,h)

def test_session_and_empty_cart(env):
    c,_=env; b,h=start(c); assert c.get(b+'/cart',headers=h).json()['items']==[]

def test_missing_key(env):
    c,_=env; b,h=start(c); assert c.get(b+'/cart').status_code==422

def test_wrong_key(env):
    c,_=env; b,h=start(c); assert c.get(b+'/cart',headers={'X-Checkout-Key':'wrong'}).status_code==404

def test_cart_total(env):
    c,connect=env; b,h=start(c); r=cart(c,b,h); assert r.json()['total']==5897 and stock(connect)==4

def test_duplicate_items(env):
    c,_=env; b,h=start(c); r=cart(c,b,h,[{'product_id':1,'quantity':1}]*2); assert r.json()['items'][0]['quantity']==2

@pytest.mark.parametrize('items,status', [([{'product_id':999,'quantity':1}],404),([{'product_id':1,'quantity':5}],409),([{'product_id':1,'quantity':6}]*2,422),([{'product_id':1,'quantity':0}],422),([{'product_id':1,'quantity':'2'}],422)])
def test_bad_cart(env,items,status):
    c,_=env; b,h=start(c); assert cart(c,b,h,items).status_code==status

def test_stale_cart_version(env):
    c,_=env; b,h=start(c); assert cart(c,b,h).status_code==200; assert cart(c,b,h).status_code==409

def test_empty_proposal(env):
    c,_=env; b,h=start(c); assert c.post(b+'/proposals',headers=h).status_code==400

def test_proposal_does_not_deduct(env):
    c,conn,b,h,p=setup(env); assert p['status']=='pending' and p['total']==5897 and stock(conn)==4

def test_confirm(env):
    c,conn,b,h,p=setup(env); r=decision(c,b,h,p); assert r.status_code==200; assert r.json()['total']==5897 and r.json()['simulated']; assert stock(conn)==2 and stock(conn,4)==7; assert c.get(b+'/cart',headers=h).json()['items']==[]

def test_repeat_confirmation(env):
    c,conn,b,h,p=setup(env); r=decision(c,b,h,p); assert r.json()==decision(c,b,h,p).json(); assert stock(conn)==2; assert len(c.get(b+'/orders',headers=h).json()['orders'])==1

def test_cancel(env):
    c,conn,b,h,p=setup(env); assert decision(c,b,h,p,False).json()['status']=='cancelled'; assert stock(conn)==4; assert decision(c,b,h,p).status_code==409

def test_missing_approval(env):
    c,conn,b,h,p=setup(env); assert c.post(b+'/proposals/'+p['proposal_id']+'/decision',headers=h,json={}).status_code==422; assert stock(conn)==4

def test_string_approval_rejected(env):
    c,conn,b,h,p=setup(env); assert decision(c,b,h,p,'true').status_code==422; assert stock(conn)==4

def test_cart_change_invalidates(env):
    c,conn,b,h,p=setup(env); assert cart(c,b,h,version=1).status_code==200; assert decision(c,b,h,p).status_code==409; assert stock(conn)==4

def test_new_proposal_invalidates_old(env):
    c,conn,b,h,p=setup(env); p2=proposal(c,b,h); assert decision(c,b,h,p).status_code==409; assert decision(c,b,h,p2).status_code==200

def test_expiration(env):
    c,conn,b,h,p=setup(env)
    with closing(conn()) as db:
        db.execute('UPDATE checkout_proposals SET expires_at=0'); db.commit()
    assert decision(c,b,h,p).status_code==409 and stock(conn)==4

def test_price_change(env):
    c,conn,b,h,p=setup(env)
    with closing(conn()) as db:
        db.execute('UPDATE products SET price=2600 WHERE id=1'); db.commit()
    assert decision(c,b,h,p).status_code==409 and stock(conn)==4

def test_stock_change_atomic(env):
    c,conn,b,h,p=setup(env)
    with closing(conn()) as db:
        db.execute('UPDATE products SET stock=0 WHERE id=4'); db.commit()
    assert decision(c,b,h,p).status_code==409 and stock(conn)==4

def test_cross_session_proposal(env):
    c,conn,b,h,p=setup(env); b2,h2=start(c); assert decision(c,b2,h2,p).status_code==404 and stock(conn)==4

def test_audit_and_order_isolation(env):
    c,conn,b,h,p=setup(env); assert decision(c,b,h,p).status_code==200; b2,h2=start(c)
    assert c.get(b2+'/orders',headers=h2).json()['orders']==[]
    assert [e['event'] for e in c.get(b+'/audit',headers=h).json()['events']]==['session_created','cart_updated','proposal_created','order_confirmed']

def test_concurrent_confirmation(env):
    c,conn,b,h,p=setup(env)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:decision(c,b,h,p),range(2)))
    assert all(r.status_code==200 for r in results); assert results[0].json()==results[1].json(); assert stock(conn)==2

def test_competing_carts(env):
    c,conn=env; b,h=start(c); b2,h2=start(c)
    for base,key in [(b,h),(b2,h2)]: assert cart(c,base,key,[{'product_id':1,'quantity':3}]).status_code==200
    p=proposal(c,b,h); p2=proposal(c,b2,h2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(decision,c,b,h,p); z=pool.submit(decision,c,b2,h2,p2)
        assert sorted([a.result().status_code,z.result().status_code])==[200,409]
    assert stock(conn)==1

def test_rollback_after_write_failure(env):
    c,conn,b,h,p=setup(env)
    with closing(conn()) as db:
        db.execute("CREATE TRIGGER reject_order BEFORE INSERT ON checkout_orders BEGIN SELECT RAISE(ABORT,'test failure'); END;"); db.commit()
    with pytest.raises(sqlite3.IntegrityError): decision(c,b,h,p)
    assert stock(conn)==4 and stock(conn,4)==8
