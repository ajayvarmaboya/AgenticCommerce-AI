
from contextlib import closing
from fastapi import APIRouter


def create_catalog_router(connect):

    router = APIRouter(
        tags=["Product catalogue"]
    )

    @router.get("/catalog")
    def catalog():

        with closing(connect()) as db:

            db.execute("PRAGMA query_only = ON")

            rows = db.execute("""
                SELECT
                    id,
                    name,
                    category,
                    price,
                    stock
                FROM products
                ORDER BY id
            """).fetchall()

            return {
                "products": [
                    dict(row) for row in rows
                ],
                "currency": "INR"
            }

    return router
