"""Isolated HTTP integration check: no real DB, no model request, no purchase."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time

import uvicorn
from fastapi import FastAPI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from checkout import create_checkout_router
from backend_quality import install_quality


def main():
    if not (ROOT / 'frontend/.test-build/recovery.js').is_file():
        raise SystemExit('Run npm test inside frontend first.')
    with TemporaryDirectory(prefix='checkout_recovery_smoke_') as tmp:
        path = Path(tmp) / 'fixture.db'
        def connect():
            db = sqlite3.connect(path)
            db.row_factory = sqlite3.Row
            return db
        with closing(connect()) as db:
            db.executescript('''CREATE TABLE products(id INTEGER PRIMARY KEY,name TEXT,category TEXT,price INTEGER,stock INTEGER);
                INSERT INTO products VALUES (1,'Wireless headphones','headphones',2499,5),(4,'USB keyboard','keyboard',899,8);''')
        app = FastAPI()
        app.include_router(create_checkout_router(connect))
        install_quality(app, connect, disable_legacy_confirm=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level='warning'))
            thread = threading.Thread(target=server.run, kwargs={'sockets':[sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 10
                while not server.started and thread.is_alive() and time.monotonic() < deadline:
                    time.sleep(.05)
                if not server.started:
                    raise RuntimeError('Isolated test server did not start')
                subprocess.run(['node', str(ROOT / 'scripts/checkout_recovery_smoke.mjs'), f'http://127.0.0.1:{port}'], cwd=ROOT, check=True, timeout=30)
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                if thread.is_alive():
                    raise RuntimeError('Isolated server did not stop')
        with closing(connect()) as db:
            assert db.execute('SELECT COUNT(*) FROM checkout_sessions').fetchone()[0] == 1
            assert db.execute('SELECT COUNT(*) FROM checkout_orders').fetchone()[0] == 0
            assert db.execute('SELECT COUNT(*) FROM checkout_proposals').fetchone()[0] == 0
            assert [tuple(r) for r in db.execute('SELECT id,stock FROM products ORDER BY id')] == [(1,5),(4,8)]
        print('PASS: fixture database contains one session, zero proposals/orders, unchanged stock.')
    print('Checkout recovery HTTP integration check passed (isolated fixture; not a browser test).')

if __name__ == '__main__':
    main()
