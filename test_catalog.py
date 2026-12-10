import sqlite3
from contextlib import closing
from fastapi import FastAPI
from fastapi.testclient import TestClient
from catalog import create_catalog_router


def test_catalog(tmp_path):
    path = tmp_path / 'catalog.db'
    with closing(sqlite3.connect(path)) as db:
        db.executescript('CREATE TABLE products(id INTEGER PRIMARY KEY,name TEXT,category TEXT,price INTEGER,stock INTEGER); CREATE TABLE proposals(id INTEGER); CREATE TABLE orders(id INTEGER); INSERT INTO products VALUES(2,"Premium headphones","headphones",3999,0),(1,"Wireless headphones","headphones",2499,5);')
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db
    app = FastAPI()
    app.include_router(create_catalog_router(connect))
    with TestClient(app) as client:
        for _ in range(2):
            r = client.get('/catalog')
            assert r.status_code == 200
            assert r.json() == {'products': [{'id':1,'name':'Wireless headphones','category':'headphones','price':2499,'stock':5},{'id':2,'name':'Premium headphones','category':'headphones','price':3999,'stock':0}], 'currency':'INR'}
    with closing(connect()) as db:
        assert db.execute('SELECT count(*) FROM proposals').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM orders').fetchone()[0] == 0
        assert db.execute('SELECT stock FROM products WHERE id=1').fetchone()[0] == 5
