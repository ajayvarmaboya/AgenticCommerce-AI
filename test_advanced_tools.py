import sqlite3
from contextlib import closing
import pytest
from pydantic import ValidationError
from advanced_tools import build_advanced_tools

@pytest.fixture
def setup(tmp_path):
    path = tmp_path / 'test.db'
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db
    with closing(connect()) as db:
        db.executescript('''CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price INTEGER, stock INTEGER);
        INSERT INTO products VALUES (1,'Wireless headphones','headphones',2499,4),
        (2,'Premium headphones','headphones',3999,2),(3,'Budget headphones','headphones',1499,0),
        (4,'USB keyboard','keyboard',899,8);
        CREATE TABLE orders(id INTEGER PRIMARY KEY);''')
        db.commit()
    registry = build_advanced_tools(connect)
    def call(name, **kwargs):
        schema, fn = registry[name]
        return fn(**schema.model_validate(kwargs).model_dump())
    return call, connect

def test_compare(setup):
    r = setup[0]('compare_products', product_ids=[2,1])
    assert r['cheapest_available_id'] == 1
    assert [p['id'] for p in r['products']] == [1,2]

def test_compare_missing(setup):
    assert setup[0]('compare_products', product_ids=[1,999])['missing_ids'] == [999]

def test_compare_duplicate(setup):
    assert 'error' in setup[0]('compare_products', product_ids=[1,1])

def test_compare_stock(setup):
    assert setup[0]('compare_products', product_ids=[1,2], quantity=5)['cheapest_available_id'] is None

def test_budget(setup):
    r = setup[0]('optimize_budget', headphones_quantity=1, keyboard_quantity=1,total_budget=4000)
    assert r['feasible'] and r['minimum_cost']==3398 and r['remaining_budget']==602

def test_budget_shortfall(setup):
    r = setup[0]('optimize_budget', headphones_quantity=1,keyboard_quantity=1,total_budget=3000)
    assert not r['feasible'] and r['shortfall']==398

def test_budget_mixed_variants(setup):
    r=setup[0]('optimize_budget', headphones_quantity=5,total_budget=20000)
    assert r['feasible'] and r['minimum_cost']==4*2499+3999
    assert len(r['items'])==2

def test_budget_insufficient_stock(setup):
    assert setup[0]('optimize_budget',headphones_quantity=7,total_budget=50000)['reason']=='insufficient_stock'

def test_budget_empty(setup):
    assert 'error' in setup[0]('optimize_budget',total_budget=4000)

@pytest.mark.parametrize('preference,expected', [('lowest_price',1),('highest_stock',1),('premium_name',2)])
def test_ranking(setup,preference,expected):
    assert setup[0]('rank_products',category='headphones',budget=5000,preference=preference)['recommendation']['id']==expected

def test_ranking_empty(setup):
    assert setup[0]('rank_products',category='headphones',budget=1000)['recommendation'] is None

def test_alternatives(setup):
    assert [p['id'] for p in setup[0]('suggest_alternatives',product_id=1,budget=5000)['alternatives']]==[2]

def test_alternatives_missing(setup):
    assert 'error' in setup[0]('suggest_alternatives',product_id=999,budget=5000)

def test_cart_total(setup):
    r=setup[0]('calculate_cart_total',items=[{'product_id':1,'quantity':2},{'product_id':4,'quantity':1}],total_budget=6000)
    assert r['total']==5897 and r['all_available'] and r['within_budget']

def test_cart_duplicate_stock(setup):
    r=setup[0]('calculate_cart_total',items=[{'product_id':1,'quantity':3},{'product_id':1,'quantity':2}])
    assert len(r['items'])==1 and not r['all_available'] and r['total']==12495

def test_cart_limit(setup):
    assert 'error' in setup[0]('calculate_cart_total',items=[{'product_id':1,'quantity':6},{'product_id':1,'quantity':5}])

def test_cart_missing(setup):
    assert setup[0]('calculate_cart_total',items=[{'product_id':999,'quantity':1}])['missing_ids']==[999]

def test_cart_over_budget(setup):
    assert setup[0]('calculate_cart_total',items=[{'product_id':1,'quantity':1}],total_budget=2000)['within_budget'] is False

@pytest.mark.parametrize('name,args', [
    ('rank_products',{'category':'phone','budget':3000}),
    ('optimize_budget',{'total_budget':-1}),
    ('calculate_cart_total',{'items':[{'product_id':1,'quantity':0}]}),
    ('suggest_alternatives',{'product_id':'1','budget':5000}),
    ('compare_products',{'product_ids':[1,2],'price':0})])
def test_invalid_args(setup,name,args):
    with pytest.raises(ValidationError): setup[0](name,**args)

def test_read_only(setup):
    call,connect=setup
    with closing(connect()) as db:
        before=[tuple(r) for r in db.execute('SELECT * FROM products ORDER BY id')]
    call('compare_products',product_ids=[1,2])
    call('optimize_budget',headphones_quantity=1,total_budget=3000)
    call('rank_products',category='headphones',budget=5000)
    call('suggest_alternatives',product_id=1,budget=5000)
    call('calculate_cart_total',items=[{'product_id':1,'quantity':2}])
    with closing(connect()) as db:
        assert before==[tuple(r) for r in db.execute('SELECT * FROM products ORDER BY id')]
        assert db.execute('SELECT count(*) FROM orders').fetchone()[0]==0
