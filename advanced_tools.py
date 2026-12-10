"""Read-only commerce intelligence for the AgenticCommerce prototype."""
from contextlib import closing
from collections import Counter
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Category = Literal['headphones', 'keyboard']
Preference = Literal['lowest_price', 'highest_stock', 'premium_name']

class Args(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

class CompareArgs(Args):
    product_ids: list[int] = Field(min_length=2, max_length=10)
    quantity: int = Field(default=1, gt=0, le=10)

class Item(Args):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=10)

class CartArgs(Args):
    items: list[Item] = Field(min_length=1, max_length=10)
    total_budget: int | None = Field(default=None, gt=0)

class OptimizeArgs(Args):
    headphones_quantity: int = Field(default=0, ge=0, le=10)
    keyboard_quantity: int = Field(default=0, ge=0, le=10)
    total_budget: int = Field(gt=0)

class RankArgs(Args):
    category: Category
    budget: int = Field(gt=0)
    quantity: int = Field(default=1, gt=0, le=10)
    preference: Preference = 'lowest_price'

class AlternativeArgs(Args):
    product_id: int = Field(gt=0)
    budget: int = Field(gt=0)
    quantity: int = Field(default=1, gt=0, le=10)

DESCRIPTIONS = {
    'compare_products': 'Compare known product IDs by unit price, stock and requested quantity; no order is created.',
    'optimize_budget': 'Find the minimum-cost in-stock basket of headphones and keyboards within a TOTAL INR budget. Specify quantities for both categories (zero if not requested). May mix product variants.',
    'rank_products': 'Rank in-stock products within a per-unit INR budget by lowest_price, highest_stock, or premium_name (name contains premium; not a quality rating).',
    'suggest_alternatives': 'Find in-stock alternatives in the same category as a known product ID, excluding that product, within a per-unit INR budget.',
    'calculate_cart_total': 'Calculate a read-only basket estimate for known product IDs and quantities. Optionally check a total INR budget. Does not create a cart or order.'
}

def build_advanced_tools(connect):
    def catalogue():
        with closing(connect()) as db:
            db.execute('PRAGMA query_only = ON')
            return [dict(row) for row in db.execute(
                'SELECT id, name, category, price, stock FROM products ORDER BY id'
            ).fetchall()]

    def compare_products(product_ids, quantity=1):
        if any(i <= 0 for i in product_ids):
            return {'error': 'Product IDs must be positive'}
        if len(set(product_ids)) < 2:
            return {'error': 'At least two distinct product IDs required'}
        by_id = {p['id']: p for p in catalogue()}
        missing = sorted(set(product_ids) - by_id.keys())
        if missing:
            return {'error': 'Product not found', 'missing_ids': missing}
        rows = [{**by_id[i], 'available': by_id[i]['stock'] >= quantity,
                 'total_price': by_id[i]['price'] * quantity}
                for i in sorted(set(product_ids))]
        rows.sort(key=lambda p: (p['price'], p['id']))
        eligible = [p for p in rows if p['available']]
        return {'products': rows, 'quantity': quantity,
                'cheapest_available_id': eligible[0]['id'] if eligible else None,
                'currency': 'INR'}

    def optimize_budget(total_budget, headphones_quantity=0, keyboard_quantity=0):
        if not headphones_quantity and not keyboard_quantity:
            return {'error': 'At least one product quantity is required'}
        products = catalogue()
        items = []
        for category, needed in [('headphones', headphones_quantity), ('keyboard', keyboard_quantity)]:
            for p in sorted((p for p in products if p['category'] == category),
                            key=lambda p: (p['price'], p['id'])):
                take = min(needed, max(0, p['stock']))
                if take:
                    items.append({'product_id': p['id'], 'name': p['name'],
                                  'quantity': take, 'unit_price': p['price'],
                                  'subtotal': take * p['price']})
                    needed -= take
                if not needed:
                    break
            if needed:
                return {'feasible': False, 'reason': 'insufficient_stock',
                        'category': category, 'missing_quantity': needed,
                        'currency': 'INR'}
        total = sum(i['subtotal'] for i in items)
        return {'feasible': total <= total_budget, 'items': items,
                'minimum_cost': total, 'total_budget': total_budget,
                'remaining_budget': max(0, total_budget - total),
                'shortfall': max(0, total - total_budget),
                'reason': 'within_budget' if total <= total_budget else 'over_budget',
                'currency': 'INR'}

    def rank_products(category, budget, quantity=1, preference='lowest_price'):
        products = [p for p in catalogue() if p['category'] == category
                    and p['price'] <= budget and p['stock'] >= quantity]
        keys = {'lowest_price': lambda p: (p['price'], p['id']),
                'highest_stock': lambda p: (-p['stock'], p['price'], p['id']),
                'premium_name': lambda p: ('premium' not in p['name'].lower(), p['price'], p['id'])}
        products.sort(key=keys[preference])
        return {'products': products, 'preference': preference, 'quantity': quantity,
                'recommendation': products[0] if products else None,
                'currency': 'INR', 'note': 'Premium name is a label, not a verified quality measure.'}

    def suggest_alternatives(product_id, budget, quantity=1):
        products = catalogue()
        original = next((p for p in products if p['id'] == product_id), None)
        if original is None:
            return {'error': 'Product not found'}
        alternatives = sorted((p for p in products if p['id'] != product_id
                               and p['category'] == original['category']
                               and p['price'] <= budget and p['stock'] >= quantity),
                              key=lambda p: (p['price'], p['id']))
        return {'original_product_id': product_id, 'alternatives': alternatives,
                'quantity': quantity, 'currency': 'INR'}

    def calculate_cart_total(items, total_budget=None):
        quantities = Counter()
        for item in items:
            quantities[item['product_id']] += item['quantity']
        if any(q > 10 for q in quantities.values()):
            return {'error': 'Maximum combined quantity per product is 10'}
        by_id = {p['id']: p for p in catalogue()}
        missing = sorted(quantities.keys() - by_id.keys())
        if missing:
            return {'error': 'Product not found', 'missing_ids': missing}
        lines = []
        for i, q in sorted(quantities.items()):
            p = by_id[i]
            lines.append({'product_id': i, 'name': p['name'], 'quantity': q,
                          'unit_price': p['price'], 'subtotal': p['price'] * q,
                          'available': p['stock'] >= q, 'stock': p['stock']})
        total = sum(p['subtotal'] for p in lines)
        return {'items': lines, 'total': total, 'all_available': all(p['available'] for p in lines),
                'total_budget': total_budget,
                'within_budget': None if total_budget is None else total <= total_budget,
                'currency': 'INR', 'order_created': False}

    return {'compare_products': (CompareArgs, compare_products),
            'optimize_budget': (OptimizeArgs, optimize_budget),
            'rank_products': (RankArgs, rank_products),
            'suggest_alternatives': (AlternativeArgs, suggest_alternatives),
            'calculate_cart_total': (CartArgs, calculate_cart_total)}
