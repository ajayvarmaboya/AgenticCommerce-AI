"""Shared disposable application setup for the local evaluation/benchmark CLI."""
import gc
import importlib
import os
import sqlite3
import sys
from contextlib import contextmanager, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient

@contextmanager
def disposable_app():
    if 'app' in sys.modules:
        raise RuntimeError('Run this CLI in a fresh Python process')
    with TemporaryDirectory(prefix='agentic_quality_') as tmp:
        path = Path(tmp) / 'commerce.db'
        os.environ['COMMERCE_DB'] = str(path)
        os.environ['COMMERCE_DISABLE_LEGACY_CONFIRM'] = '1'
        os.environ['COMMERCE_MEMORY_DB'] = str(Path(tmp) / 'memory.db')
        module = importlib.import_module('app')
        if Path(module.DB).resolve() != path.resolve():
            raise RuntimeError('Refusing to run: app.DB is not the disposable database')
        with closing(module.connect()) as db:
            rows = [tuple(r) for r in db.execute('SELECT id,price,stock FROM products ORDER BY id')]
        expected = [(1,2499,5),(2,3999,2),(3,1499,0),(4,899,8)]
        if rows != expected:
            raise RuntimeError('Seed catalogue differs; review evaluation fixtures before proceeding')
        with TestClient(module.app, raise_server_exceptions=False) as client:
            # Verify quality layer is installed and legacy confirmation disabled.
            if client.get('/health/live').status_code != 200:
                raise RuntimeError('Install backend_quality in app.py first')
            if client.post('/confirm', json={'token':'synthetic','confirmed':True}).status_code != 403:
                raise RuntimeError('Legacy confirmation is not disabled')
            try:
                yield client, path
            finally:
                pass
            gc.collect()


def snapshot(path):
    """Compare complete application-table rows in an isolated DB; never emit them."""
    with closing(sqlite3.connect(path)) as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {name: sorted(db.execute('SELECT * FROM "' + name.replace('"','""') + '"').fetchall(), key=repr) for name in names}
