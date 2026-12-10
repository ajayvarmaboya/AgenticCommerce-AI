
import test from 'node:test';
import assert from 'node:assert/strict';

import {
    ApiError
} from '../.test-build/api.js';

import {
    isMissingSession,
    isCartConflict,
    loadCheckout,
    updateWithRecovery
} from '../.test-build/recovery.js';

// ========================================
// TEST FIXTURES
// ========================================

const session = {
    session_id: 'demo',
    checkout_key: 'synthetic',
    cart_version: 0
};

const cart = {
    cart_version: 1,
    items: [
        {
            product_id: 1,
            quantity: 1,
            name: 'Wireless headphones',
            unit_price: 2499,
            line_total: 2499
        }
    ],
    total: 2499,
    currency: 'INR'
};

const desired = [
    {
        product_id: 4,
        quantity: 1
    }
];

const err = (status, detail) =>
    new ApiError(
        status,
        `http_${status}`,
        detail,
        null,
        null
    );

// ========================================
// MOCK BACKEND
// ========================================

function setup(
    t,
    {
        writeStatus = 409,
        writeDetail = 'Cart version changed',
        readStatus = 200,
        readDetail = 'Checkout session not found',
        networkWrite = false,
        failPath = '/orders'
    } = {}
) {
    const calls = [];

    t.mock.method(
        globalThis,
        'fetch',
        async (url, opts) => {
            calls.push({
                url,
                method: opts.method,
                body: opts.body,
                headers: opts.headers
            });

            // Simulate cart mutation requests

            if (opts.method === 'PUT') {
                if (networkWrite) {
                    throw Error('offline');
                }

                return new Response(
                    JSON.stringify(
                        writeStatus === 200
                            ? cart
                            : { detail: writeDetail }
                    ),
                    {
                        status: writeStatus
                    }
                );
            }

            // Prevent unexpected mutation operations

            if (opts.method !== 'GET') {
                throw Error('Unexpected mutation');
            }

            // Simulate failed synchronization requests

            if (
                url.endsWith(failPath) &&
                readStatus !== 200
            ) {
                return new Response(
                    JSON.stringify({
                        detail: readDetail
                    }),
                    {
                        status: readStatus
                    }
                );
            }

            // Simulate successful read requests

            return new Response(
                JSON.stringify(
                    url.endsWith('/cart')
                        ? cart
                        : url.endsWith('/orders')
                            ? { orders: [] }
                            : { events: [] }
                )
            );
        }
    );

    return calls;
}

// ========================================
// TEST 1 — INVALID SESSION DETECTION
// ========================================

test('missing session recognized narrowly', () => {
    assert.equal(
        isMissingSession(
            err(404, 'Checkout session not found')
        ),
        true
    );

    assert.equal(
        isMissingSession(
            err(404, 'Product not found')
        ),
        false
    );

    assert.equal(
        isMissingSession(
            err(404, 'Proposal not found')
        ),
        false
    );

    assert.equal(
        isMissingSession(
            err(500, 'Checkout session not found')
        ),
        false
    );

    assert.equal(
        isMissingSession(Error('offline')),
        false
    );
});

// ========================================
// TEST 2 — CART CONFLICT DETECTION
// ========================================

test('version conflict recognized narrowly', () => {
    assert.equal(
        isCartConflict(
            err(409, 'Cart version changed')
        ),
        true
    );

    assert.equal(
        isCartConflict(
            err(409, 'Insufficient inventory')
        ),
        false
    );

    assert.equal(
        isCartConflict(
            err(422, 'Cart version changed')
        ),
        false
    );
});

// ========================================
// TEST 3 — NORMAL SUCCESSFUL UPDATE
// ========================================

test('successful write does not trigger recovery reads', async t => {
    const c = setup(t, {
        writeStatus: 200
    });

    assert.deepEqual(
        await updateWithRecovery(
            session,
            0,
            desired
        ),
        {
            kind: 'updated',
            cart
        }
    );

    assert.deepEqual(
        c.map(x => x.method),
        ['PUT']
    );
});

// ========================================
// TEST 4 — STALE CART RECOVERY
// ========================================

test('stale write refreshes current server state without retry', async t => {
    const c = setup(t);

    const r = await updateWithRecovery(
        session,
        0,
        desired
    );

    assert.equal(
        r.kind,
        'rejected'
    );

    assert.equal(
        isCartConflict(r.error),
        true
    );

    assert.deepEqual(
        r.snapshot,
        {
            cart,
            orders: [],
            audit: []
        }
    );

    assert.equal(
        c.filter(x => x.method === 'PUT').length,
        1
    );

    assert.equal(
        c.filter(x => x.method === 'GET').length,
        3
    );

    assert.deepEqual(
        JSON.parse(c[0].body),
        {
            expected_version: 0,
            items: desired
        }
    );
});

// ========================================
// TEST 5 — INVALID SESSION RECOVERY
// ========================================

test('missing session write does not create replacement or retry', async t => {
    const c = setup(t, {
        writeStatus: 404,
        writeDetail: 'Checkout session not found'
    });

    const r = await updateWithRecovery(
        session,
        0,
        desired
    );

    assert.equal(
        r.kind,
        'unsynchronized'
    );

    assert.equal(
        isMissingSession(r.syncError),
        true
    );

    assert.deepEqual(
        c.map(x => x.method),
        ['PUT']
    );
});

// ========================================
// TEST 6 — PRODUCT NOT FOUND
// ========================================

test('product missing is not treated as invalid session', async t => {
    const c = setup(t, {
        writeStatus: 404,
        writeDetail: 'Product not found'
    });

    const r = await updateWithRecovery(
        session,
        0,
        desired
    );

    assert.equal(
        r.kind,
        'rejected'
    );

    assert.equal(
        isMissingSession(r.error),
        false
    );

    assert.equal(c.length, 4);
});

// ========================================
// TEST 7 — SYNCHRONIZATION FAILURE
// ========================================

test('failed synchronization does not publish partial snapshot', async t => {
    const c = setup(t, {
        readStatus: 500,
        readDetail: 'Server error'
    });

    const r = await updateWithRecovery(
        session,
        0,
        desired
    );

    assert.equal(
        r.kind,
        'unsynchronized'
    );

    assert.equal(
        r.syncError.status,
        500
    );

    assert.equal(
        'snapshot' in r,
        false
    );

    assert.equal(
        c.filter(x => x.method === 'PUT').length,
        1
    );
});

// ========================================
// TEST 8 — SESSION REJECTED DURING REFRESH
// ========================================

test('session rejected during refresh is surfaced', async t => {
    setup(t, {
        readStatus: 404
    });

    await assert.rejects(
        loadCheckout(session),
        isMissingSession
    );
});

// ========================================
// TEST 9 — NETWORK FAILURE RECOVERY
// ========================================

test('network failure triggers only read recovery, never repeats write', async t => {
    const c = setup(t, {
        networkWrite: true
    });

    const r = await updateWithRecovery(
        session,
        0,
        desired
    );

    assert.equal(
        r.kind,
        'rejected'
    );

    assert.equal(
        r.error.code,
        'network_error'
    );

    assert.equal(
        c.filter(x => x.method === 'PUT').length,
        1
    );

    assert.equal(
        c.filter(x => x.method === 'GET').length,
        3
    );
});

// ========================================
// TEST 10 — AUTHENTICATED STATE RETRIEVAL
// ========================================

test('initial snapshot uses exactly three authenticated GET requests', async t => {
    const c = setup(t);

    assert.deepEqual(
        await loadCheckout(session),
        {
            cart,
            orders: [],
            audit: []
        }
    );

    assert.deepEqual(
        c.map(x => [x.url, x.method]),
        [
            [
                '/api/checkout/demo/cart',
                'GET'
            ],
            [
                '/api/checkout/demo/orders',
                'GET'
            ],
            [
                '/api/checkout/demo/audit',
                'GET'
            ]
        ]
    );

    assert.ok(
        c.every(
            x =>
                x.headers['X-Checkout-Key'] ===
                session.checkout_key
        )
    );
});
