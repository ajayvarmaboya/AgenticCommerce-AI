"""Local simulated checkout. Never register these functions as LLM tools."""
import hashlib
import json
import secrets
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager, closing
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

TTL_SECONDS = 300
SCHEMA = '''
CREATE TABLE IF NOT EXISTS checkout_sessions (
    id TEXT PRIMARY KEY, key_hash TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0,
    cart TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS checkout_proposals (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, version INTEGER NOT NULL,
    quote TEXT NOT NULL, expires_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS checkout_orders (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, proposal_id TEXT NOT NULL UNIQUE,
    quote TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS checkout_audit (
    id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, event TEXT NOT NULL,
    reference TEXT, created_at INTEGER NOT NULL
);
'''

class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')

class CartItem(StrictModel):
    product_id: int = Field(gt=0, le=2147483647)
    quantity: int = Field(gt=0, le=10)

class CartUpdate(StrictModel):
    items: list[CartItem] = Field(max_length=20)
    expected_version: int = Field(ge=0)

class Decision(StrictModel):
    approved: bool

Key = Annotated[str, Header(alias='X-Checkout-Key', min_length=1, max_length=128)]


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def fail(status, message):
    raise HTTPException(status_code=status, detail=message)


@contextmanager
def transaction(connect):
    with closing(connect()) as db:
        # Existing connect() initializes the original schema before returning.
        db.executescript(SCHEMA)
        db.execute('BEGIN IMMEDIATE')
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def session(db, sid, key):
    row = db.execute('SELECT * FROM checkout_sessions WHERE id=?', (sid,)).fetchone()
    if row is None or not secrets.compare_digest(row['key_hash'], digest(key)):
        fail(404, 'Checkout session not found')
    return row


def audit(db, sid, event, reference=None):
    db.execute('INSERT INTO checkout_audit(session_id,event,reference,created_at) VALUES(?,?,?,?)',
               (sid, event, reference, int(time.time())))


def quote(db, items, require_stock=True):
    lines = []
    for item in items:
        row = db.execute('SELECT id,name,price,stock FROM products WHERE id=?', (item['product_id'],)).fetchone()
        if row is None:
            fail(404, 'Product not found')
        qty = item['quantity']
        if row['price'] < 0 or row['stock'] < 0:
            fail(409, 'Invalid catalogue data')
        if require_stock and row['stock'] < qty:
            fail(409, 'Insufficient inventory')
        lines.append({'product_id': row['id'], 'name': row['name'], 'unit_price': row['price'],
                      'quantity': qty, 'line_total': row['price'] * qty})
    return {'items': lines, 'total': sum(x['line_total'] for x in lines), 'currency': 'INR'}


def proposal_view(row):
    status = row['status']
    if status == 'pending' and row['expires_at'] <= int(time.time()):
        status = 'expired'
    return {'proposal_id': row['id'], 'cart_version': row['version'],
            'status': status, 'expires_at': row['expires_at'],
            'requires_confirmation': status == 'pending', **json.loads(row['quote'])}


def order_view(row):
    return {'order_id': row['id'], 'proposal_id': row['proposal_id'],
            'created_at': row['created_at'], 'status': 'confirmed', 'simulated': True,
            **json.loads(row['quote'])}


def create_checkout_router(connect):
    router = APIRouter(prefix='/checkout', tags=['Human-approved checkout'])

    @router.post('/sessions', status_code=201)
    def new_session():
        sid, key = secrets.token_hex(16), secrets.token_urlsafe(32)
        with transaction(connect) as db:
            db.execute('INSERT INTO checkout_sessions(id,key_hash) VALUES(?,?)', (sid, digest(key)))
            audit(db, sid, 'session_created')
        return {'session_id': sid, 'checkout_key': key, 'cart_version': 0}

    @router.get('/{sid}/cart')
    def get_cart(sid: str, key: Key):
        with transaction(connect) as db:
            s = session(db, sid, key)
            return {'cart_version': s['version'], **quote(db, json.loads(s['cart']), False)}

    @router.put('/{sid}/cart')
    def set_cart(sid: str, body: CartUpdate, key: Key):
        with transaction(connect) as db:
            s = session(db, sid, key)
            if s['version'] != body.expected_version:
                fail(409, 'Cart version changed')
            counts = Counter()
            for item in body.items:
                counts[item.product_id] += item.quantity
            if any(qty > 10 for qty in counts.values()):
                fail(422, 'Maximum combined quantity per product is 10')
            items = [{'product_id': pid, 'quantity': qty} for pid, qty in sorted(counts.items())]
            result = quote(db, items)
            db.execute('UPDATE checkout_sessions SET cart=?,version=version+1 WHERE id=?', (json.dumps(items), sid))
            db.execute("UPDATE checkout_proposals SET status='superseded' WHERE session_id=? AND status='pending'", (sid,))
            audit(db, sid, 'cart_updated')
            return {'cart_version': s['version'] + 1, **result}

    @router.post('/{sid}/proposals', status_code=201)
    def propose(sid: str, key: Key):
        with transaction(connect) as db:
            s = session(db, sid, key)
            items = json.loads(s['cart'])
            if not items:
                fail(400, 'Cart is empty')
            result = quote(db, items)
            db.execute("UPDATE checkout_proposals SET status='superseded' WHERE session_id=? AND status='pending'", (sid,))
            pid = secrets.token_hex(16)
            db.execute('INSERT INTO checkout_proposals(id,session_id,version,quote,expires_at) VALUES(?,?,?,?,?)',
                       (pid, sid, s['version'], json.dumps(result), int(time.time()) + TTL_SECONDS))
            audit(db, sid, 'proposal_created', pid)
            return proposal_view(db.execute('SELECT * FROM checkout_proposals WHERE id=?', (pid,)).fetchone())

    @router.post('/{sid}/proposals/{pid}/decision')
    def decide(sid: str, pid: str, body: Decision, key: Key):
        with transaction(connect) as db:
            s = session(db, sid, key)
            p = db.execute('SELECT * FROM checkout_proposals WHERE id=? AND session_id=?', (pid, sid)).fetchone()
            if p is None:
                fail(404, 'Proposal not found')
            if p['status'] == 'confirmed' and body.approved:
                existing = db.execute('SELECT * FROM checkout_orders WHERE proposal_id=?', (pid,)).fetchone()
                return order_view(existing)
            if p['status'] == 'cancelled' and not body.approved:
                return {'proposal_id': pid, 'status': 'cancelled', 'order_created': False}
            if p['status'] != 'pending' or p['version'] != s['version']:
                fail(409, 'Proposal is no longer pending')
            if p['expires_at'] <= int(time.time()):
                fail(409, 'Proposal expired; request a fresh quote')
            if not body.approved:
                db.execute("UPDATE checkout_proposals SET status='cancelled' WHERE id=?", (pid,))
                audit(db, sid, 'proposal_cancelled', pid)
                return {'proposal_id': pid, 'status': 'cancelled', 'order_created': False}
            old_quote = json.loads(p['quote'])
            current_quote = quote(db, json.loads(s['cart']))
            if current_quote != old_quote:
                fail(409, 'Quote changed; request a fresh proposal')
            for item in old_quote['items']:
                updated = db.execute('UPDATE products SET stock=stock-? WHERE id=? AND stock>=? AND price=?',
                    (item['quantity'], item['product_id'], item['quantity'], item['unit_price']))
                if updated.rowcount != 1:
                    fail(409, 'Inventory or price changed')
            oid = secrets.token_hex(16)
            db.execute('INSERT INTO checkout_orders VALUES(?,?,?,?,?)',
                       (oid, sid, pid, p['quote'], int(time.time())))
            db.execute("UPDATE checkout_proposals SET status='confirmed' WHERE id=?", (pid,))
            db.execute("UPDATE checkout_sessions SET cart='[]',version=version+1 WHERE id=?", (sid,))
            audit(db, sid, 'order_confirmed', oid)
            return order_view(db.execute('SELECT * FROM checkout_orders WHERE id=?', (oid,)).fetchone())

    @router.get('/{sid}/orders')
    def orders(sid: str, key: Key):
        with transaction(connect) as db:
            session(db, sid, key)
            rows = db.execute('SELECT * FROM checkout_orders WHERE session_id=? ORDER BY created_at,id', (sid,)).fetchall()
            return {'orders': [order_view(row) for row in rows]}

    @router.get('/{sid}/audit')
    def audit_history(sid: str, key: Key):
        with transaction(connect) as db:
            session(db, sid, key)
            rows = db.execute('SELECT event,reference,created_at FROM checkout_audit WHERE session_id=? ORDER BY id', (sid,)).fetchall()
            return {'events': [dict(row) for row in rows]}

    return router
