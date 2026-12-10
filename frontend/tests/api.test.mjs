
import test from 'node:test';
import assert from 'node:assert/strict';

import {
    api,
    request,
    ApiError
} from '../.test-build/api.js';

const s = {
    session_id: 'abc',
    checkout_key: 'private',
    cart_version: 0
};

function mock(t, body = {}, status = 200, headers = {}) {
    const calls = [];

    t.mock.method(
        globalThis,
        'fetch',
        async (url, opts) => {
            calls.push({ url, opts });

            return new Response(
                JSON.stringify(body),
                { status, headers }
            );
        }
    );

    return calls;
}

// TEST 1 — Catalogue API

test('catalogue uses read-only route', async t => {
    const c = mock(t, { products: [] });

    await api.catalog();

    assert.equal(c[0].url, '/api/catalog');
    assert.equal(c[0].opts.method, 'GET');
});

// TEST 2 — AI conversation isolation

test('memory chat never sends checkout key', async t => {
    const c = mock(t);

    await api.chat('sid', 'question');

    assert.deepEqual(
        JSON.parse(c[0].opts.body),
        {
            session_id: 'sid',
            message: 'question'
        }
    );

    assert.equal(
        c[0].opts.headers['X-Checkout-Key'],
        undefined
    );
});

// TEST 3 — Cart version and authorization

test('cart update uses expected version and key', async t => {
    const c = mock(t);

    await api.update(s, 3, [
        {
            product_id: 1,
            quantity: 2
        }
    ]);

    assert.equal(
        c[0].url,
        '/api/checkout/abc/cart'
    );

    assert.equal(c[0].opts.method, 'PUT');

    assert.equal(
        c[0].opts.headers['X-Checkout-Key'],
        'private'
    );

    assert.equal(
        JSON.parse(c[0].opts.body).expected_version,
        3
    );
});

// TEST 4 — Checkout proposal

test('proposal creation is not confirmation', async t => {
    const c = mock(t);

    await api.propose(s);

    assert.equal(
        c[0].url,
        '/api/checkout/abc/proposals'
    );

    assert.equal(c[0].opts.body, undefined);
});

// TEST 5 — Explicit human approval

test('decision explicit boolean true', async t => {
    const c = mock(t);

    await api.decide(s, 'p', true);

    assert.equal(
        c[0].url,
        '/api/checkout/abc/proposals/p/decision'
    );

    assert.deepEqual(
        JSON.parse(c[0].opts.body),
        {
            approved: true
        }
    );
});

// TEST 6 — Checkout cancellation

test('decision explicit boolean false', async t => {
    const c = mock(t);

    await api.decide(s, 'p', false);

    assert.deepEqual(
        JSON.parse(c[0].opts.body),
        {
            approved: false
        }
    );
});

// TEST 7 — Rate-limit error metadata

test('rate limit errors retain safe metadata', async t => {
    mock(
        t,
        {
            detail: 'Busy',
            code: 'provider_rate_limited'
        },
        503,
        {
            'Retry-After': '23',
            'X-Request-ID': 'req'
        }
    );

    await assert.rejects(
        api.chat('sid', 'q'),
        e =>
            e instanceof ApiError &&
            e.status === 503 &&
            e.retryAfter === '23' &&
            e.requestId === 'req'
    );
});

// TEST 8 — Conflict must not trigger write retry

test('conflict not automatically retried', async t => {
    const c = mock(
        t,
        {
            detail: 'Cart version changed'
        },
        409
    );

    await assert.rejects(
        api.update(s, 0, []),
        e => e.status === 409
    );

    assert.equal(c.length, 1);
});

// TEST 9 — Network failure handling

test('connection failure not automatically retried', async t => {
    let n = 0;

    t.mock.method(
        globalThis,
        'fetch',
        async () => {
            n++;
            throw new Error('offline');
        }
    );

    await assert.rejects(
        request('/health/ready'),
        e => e.code === 'network_error'
    );

    assert.equal(n, 1);
});

// TEST 10 — Cart serialization regression

test('cart update sends only writable item fields', async t => {
    const c = mock(t);

    await api.update(s, 1, [
        {
            product_id: 1,
            quantity: 1,
            name: 'Wireless headphones',
            unit_price: 2499,
            line_total: 2499
        },
        {
            product_id: 4,
            quantity: 1
        }
    ]);

    assert.deepEqual(
        JSON.parse(c[0].opts.body),
        {
            expected_version: 1,
            items: [
                {
                    product_id: 1,
                    quantity: 1
                },
                {
                    product_id: 4,
                    quantity: 1
                }
            ]
        }
    );
});
