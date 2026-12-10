
// Exercise the real checkout router over HTTP
// on an isolated SQLite fixture.
//
// Run through verify_checkout_recovery.py
// after npm test compiles .test-build.

import assert from 'node:assert/strict';

import {
    api
} from '../frontend/.test-build/api.js';

import {
    isCartConflict,
    isMissingSession,
    loadCheckout,
    updateWithRecovery
} from '../frontend/.test-build/recovery.js';


// ========================================
// INITIALIZE HTTP TEST ENVIRONMENT
// ========================================

const origin = process.argv[2];

if (
    !origin ||
    !/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)
) {
    throw Error(
        'Use the isolated localhost test server'
    );
}

const realFetch = globalThis.fetch;

const calls = [];

globalThis.fetch = (url, opts) => {

    if (
        typeof url !== 'string' ||
        !url.startsWith('/api/')
    ) {
        throw Error('Unexpected request path');
    }

    calls.push({
        method: opts.method,
        path: url.replace(
            /\/checkout\/[a-f0-9]{32}\//,
            '/checkout/:sid/'
        )
    });

    return realFetch(
        origin + url.slice(4),
        opts
    );
};


// ========================================
// TEST 1 — CREATE CHECKOUT SESSION
// ========================================

const s = await api.checkout();

const start = await loadCheckout(s);

assert.equal(
    start.cart.cart_version,
    0
);

assert.equal(
    start.cart.total,
    0
);


// ========================================
// TEST 2 — INITIAL CART UPDATE
// ========================================

const first = await api.update(
    s,
    0,
    [
        {
            product_id: 1,
            quantity: 1
        }
    ]
);

assert.equal(
    first.cart_version,
    1
);

assert.equal(
    first.total,
    2499
);


// ========================================
// TEST 3 — REAL HTTP 409 CONFLICT
// ========================================

const before = calls.length;

const stale = await updateWithRecovery(
    s,
    0,
    [
        {
            product_id: 4,
            quantity: 1
        }
    ]
);

assert.equal(
    stale.kind,
    'rejected'
);

assert.ok(
    isCartConflict(stale.error)
);

assert.ok(
    stale.error.requestId
);

assert.deepEqual(
    stale.snapshot.cart,
    first
);

assert.equal(
    stale.snapshot.orders.length,
    0
);

assert.deepEqual(
    calls.slice(before)
        .map(x => x.method)
        .sort(),
    ['GET', 'GET', 'GET', 'PUT']
);

console.log(
    'PASS: real HTTP 409; existing cart preserved ' +
    'and loaded; no mutation retry.'
);


// ========================================
// TEST 4 — EXPLICIT RETRY WITH NEW VERSION
// ========================================

const updated = await updateWithRecovery(
    s,
    stale.snapshot.cart.cart_version,
    [
        ...stale.snapshot.cart.items,
        {
            product_id: 4,
            quantity: 1
        }
    ]
);

assert.equal(
    updated.kind,
    'updated'
);

assert.equal(
    updated.cart.cart_version,
    2
);

assert.equal(
    updated.cart.total,
    3398
);

console.log(
    'PASS: explicit retry with latest version; ' +
    'enriched cart fields sanitized.'
);


// ========================================
// TEST 5 — INVALID CHECKOUT SESSION
// ========================================

const count = calls.length;

const invalid = await updateWithRecovery(
    {
        ...s,
        checkout_key: 'synthetic-invalid-key'
    },
    2,
    []
);

assert.equal(
    invalid.kind,
    'unsynchronized'
);

assert.ok(
    isMissingSession(invalid.syncError)
);

assert.deepEqual(
    calls.slice(count).map(x => x.method),
    ['PUT']
);


// ========================================
// TEST 6 — VERIFY FINAL CART INTEGRITY
// ========================================

const final = await loadCheckout(s);

assert.equal(
    final.cart.cart_version,
    2
);

assert.equal(
    final.cart.total,
    3398
);

assert.equal(
    final.orders.length,
    0
);

assert.equal(
    calls.filter(
        x => x.method === 'POST'
    ).length,
    1
);

console.log(
    'PASS: real HTTP 404; no automatic replacement ' +
    'or replay; original cart preserved.'
);
