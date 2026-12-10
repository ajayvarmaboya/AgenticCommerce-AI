
from contextlib import closing
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from advanced_tools import (
    build_advanced_tools,
    DESCRIPTIONS
)

# =====================================
# TOOL ARGUMENT SCHEMAS
# =====================================

class ToolArguments(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )


class ProductSearchArgs(ToolArguments):
    category: Literal["headphones", "keyboard"]
    budget: int = Field(gt=0)
    quantity: int = Field(default=1, gt=0, le=10)


class InventoryArgs(ToolArguments):
    product_id: int = Field(gt=0)
    quantity: int = Field(default=1, gt=0, le=10)


# =====================================
# COMMERCE TOOLS
# =====================================

def build_commerce_tools(connect):

    # Tool 1: Product search

    def search_products(category, budget, quantity=1):

        with closing(connect()) as db:

            rows = db.execute(
                """
                SELECT *
                FROM products
                WHERE category = ?
                AND price <= ?
                AND stock >= ?
                ORDER BY price, id
                """,
                (category, budget, quantity)
            ).fetchall()

            products = [dict(row) for row in rows]

        return {
            "products": products,
            "count": len(products),
            "budget_per_unit": budget,
            "quantity": quantity,
            "currency": "INR"
        }


    # Tool 2: Inventory check

    def check_inventory(product_id, quantity=1):

        with closing(connect()) as db:

            row = db.execute(
                """
                SELECT *
                FROM products
                WHERE id = ?
                """,
                (product_id,)
            ).fetchone()

            if row is None:
                return {
                    "error": "Product not found"
                }

            product = dict(row)

        return {
            "product_id": product["id"],
            "name": product["name"],
            "unit_price": product["price"],
            "available_stock": product["stock"],
            "requested_quantity": quantity,
            "available": product["stock"] >= quantity,
            "total_price": product["price"] * quantity,
            "currency": "INR"
        }


    # Tool 3: Product recommendation

    def recommend_product(category, budget, quantity=1):

        result = search_products(
            category,
            budget,
            quantity
        )

        products = result["products"]

        if not products:
            return {
                "recommendation": None,
                "message": (
                    "No matching products available "
                    "within the requested budget."
                )
            }

        best = products[0]

        return {
            "recommendation": best,
            "quantity": quantity,
            "total_price": best["price"] * quantity,
            "currency": "INR",
            "reason": (
                "Lowest-priced available product "
                "matching your requirements."
            )
        }


    # Tool registry / allowlist

    registry = {
        "search_products": (
            ProductSearchArgs,
            search_products
        ),
        "check_inventory": (
            InventoryArgs,
            check_inventory
        ),
        "recommend_product": (
            ProductSearchArgs,
            recommend_product
        )
    }

    registry.update(build_advanced_tools(connect))

    return registry


# =====================================
# TOOL DEFINITIONS FOR THE LLM
# =====================================

def create_tool_definitions(registry):

    descriptions = {
        "search_products": (
            "Find available products by category, "
            "maximum unit price in INR and quantity."
        ),
        "check_inventory": (
            "Check stock availability and total price "
            "for a known product ID and quantity."
        ),
        "recommend_product": (
            "Recommend the lowest-priced in-stock "
            "product within the customer's unit budget."
        )
    }

    descriptions.update(DESCRIPTIONS)

    definitions = []

    for name, (schema, function) in registry.items():

        definitions.append({
            "type": "function",
            "function": {
                "name": name,
                "description": descriptions[name],
                "parameters": schema.model_json_schema()
            }
        })

    return definitions
