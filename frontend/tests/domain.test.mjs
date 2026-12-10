
import test from 'node:test';
import assert from 'node:assert/strict';

import {
    changeQuantity,
    canApprove,
    filterProducts,
    parseCheckout,
    money
} from '../.test-build/domain.js';

const items = [
    {
        product_id: 1,
        quantity: 2
    }
];

const cart = {
    cart_version: 2,
    items: [
        {
            product_id: 1,
            quantity: 2,
            name: 'Wireless',
            unit_price: 2499,
            line_total: 4998
        }
    ],
    total: 4998,
    currency: 'INR'
};

const proposal = {
    ...cart,
    proposal_id: 'p',
    status: 'pending',
    requires_confirmation: true,
    expires_at: 100
};

// ========================================
// CART QUANTITY TESTS
// ========================================

// TEST 1

test('add quantity immutably', () => {
    assert.deepEqual(
        changeQuantity(items, 1, 1),
        [
            {
                product_id: 1,
                quantity: 3
            }
        ]
    );

    assert.equal(items[0].quantity, 2);
});

// TEST 2

test('add distinct item sorted', () => {
    assert.deepEqual(
        changeQuantity(
            [
                {
                    product_id: 4,
                    quantity: 1
                }
            ],
            1,
            1
        ),
        [
            {
                product_id: 1,
                quantity: 1
            },
            {
                product_id: 4,
                quantity: 1
            }
        ]
    );
});

// TEST 3

test('remove item', () => {
    assert.deepEqual(
        changeQuantity(items, 1, -2),
        []
    );
});

// TEST 4

test('quantity maximum', () => {
    assert.throws(
        () => changeQuantity(items, 1, 9)
    );
});

// TEST 5

test('reject invalid quantity', () => {
    assert.throws(
        () => changeQuantity(items, 1, 0.5)
    );
});

// ========================================
// CHECKOUT APPROVAL TESTS
// ========================================

// TEST 6

test('valid approval', () => {
    assert.equal(
        canApprove(proposal, cart, 99, false),
        true
    );
});

// TEST 7

test('expired quote', () => {
    assert.equal(
        canApprove(proposal, cart, 100, false),
        false
    );
});

// TEST 8

test('stale quote', () => {
    assert.equal(
        canApprove(
            proposal,
            {
                ...cart,
                cart_version: 3
            },
            99,
            false
        ),
        false
    );
});

// TEST 9

test('busy disables approval', () => {
    assert.equal(
        canApprove(proposal, cart, 99, true),
        false
    );
});

// TEST 10

test('cancelled quote', () => {
    assert.equal(
        canApprove(
            {
                ...proposal,
                status: 'cancelled'
            },
            cart,
            99,
            false
        ),
        false
    );
});

// TEST 11

test('missing quote', () => {
    assert.equal(
        canApprove(null, cart, 99, false),
        false
    );
});

// TEST 12

test('missing confirmation flag', () => {
    assert.equal(
        canApprove(
            {
                ...proposal,
                requires_confirmation: false
            },
            cart,
            99,
            false
        ),
        false
    );
});

// TEST 13

test('empty quote', () => {
    assert.equal(
        canApprove(
            {
                ...proposal,
                items: []
            },
            cart,
            99,
            false
        ),
        false
    );
});

// ========================================
// PRODUCT FILTERING TESTS
// ========================================

const products = [
    {
        id: 1,
        name: 'Wireless headphones',
        category: 'headphones',
        price: 2499,
        stock: 5
    },
    {
        id: 2,
        name: 'Budget headphones',
        category: 'headphones',
        price: 1499,
        stock: 0
    },
    {
        id: 4,
        name: 'USB keyboard',
        category: 'keyboard',
        price: 899,
        stock: 8
    }
];

// TEST 14

test('filter by name and category', () => {
    assert.deepEqual(
        filterProducts(
            products,
            ' USB ',
            'keyboard',
            null,
            false
        ).map(p => p.id),
        [4]
    );
});

// TEST 15

test('filter by budget', () => {
    assert.deepEqual(
        filterProducts(
            products,
            '',
            'all',
            1500,
            false
        ).map(p => p.id),
        [2, 4]
    );
});

// TEST 16

test('filter by stock', () => {
    assert.deepEqual(
        filterProducts(
            products,
            '',
            'all',
            null,
            true
        ).map(p => p.id),
        [1, 4]
    );
});

// ========================================
// SESSION STORAGE TESTS
// ========================================

// TEST 17

test('invalid stored session', () => {
    assert.equal(
        parseCheckout('bad'),
        null
    );
});

// TEST 18

test('valid stored checkout session', () => {
    const s = {
        session_id: 'a'.repeat(32),
        checkout_key: 'key',
        cart_version: 0
    };

    assert.deepEqual(
        parseCheckout(JSON.stringify(s)),
        s
    );
});

// ========================================
// CURRENCY FORMATTING
// ========================================

// TEST 19

test('INR format', () => {
    assert.equal(
        money(3398),
        '₹3,398'
    );
});

// ========================================
// CART SERIALIZATION REGRESSION
// ========================================

// TEST 20

test('adding second product strips existing server quote fields', () => {
    assert.deepEqual(
        changeQuantity(cart.items, 4, 1),
        [
            {
                product_id: 1,
                quantity: 2
            },
            {
                product_id: 4,
                quantity: 1
            }
        ]
    );
});
