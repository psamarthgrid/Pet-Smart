from fastapi import APIRouter, Depends

from app import db
from app.auth import CurrentUser, get_current_user, require_household
from app.embeddings import embed_text, to_pg_vector
from app.errors import ApiError

router = APIRouter()


# Catalog browse/search. With `q`, ranks by semantic similarity over
# product_embeddings; without it, a plain filtered list. Not household-scoped
# — any logged-in user can browse the shared catalog — so this only needs
# get_current_user (someone logged in at all), not require_household.
@router.get("/food-orders/products")
async def search_products(
    q: str | None = None,
    category: str | None = None,
    species: str | None = None,
    limit: int | None = None,
    user: CurrentUser = Depends(get_current_user),
):
    max_rows = limit or 20

    if q:
        vec = to_pg_vector(await embed_text(q))
        return await db.fetch(
            """
            SELECT p.*, 1 - (pe.embedding <=> $1::vector) AS similarity
            FROM food_orders.product_embeddings pe
            JOIN food_orders.products p ON p.product_id = pe.product_id
            WHERE p.is_active = true
              AND ($2::text IS NULL OR p.category = $2)
              AND ($3::text IS NULL OR $3 = ANY(p.species_compatibility))
            ORDER BY pe.embedding <=> $1::vector
            LIMIT $4
            """,
            vec,
            category,
            species,
            max_rows,
        )

    return await db.fetch(
        """
        SELECT * FROM food_orders.products
        WHERE is_active = true
          AND ($1::text IS NULL OR category = $1)
          AND ($2::text IS NULL OR $2 = ANY(species_compatibility))
        ORDER BY name
        LIMIT $3
        """,
        category,
        species,
        max_rows,
    )


ORDER_ITEMS_SUBQUERY = """
(SELECT jsonb_agg(jsonb_build_object(
   'product_id', oi.product_id, 'name', p.name,
   'quantity', oi.quantity, 'unit_price', oi.unit_price, 'line_total', oi.line_total
 ))
 FROM food_orders.order_items oi
 JOIN food_orders.products p ON p.product_id = oi.product_id
 WHERE oi.order_id = o.order_id) AS items
"""


@router.get("/food-orders/orders")
async def get_orders(
    household_id: str, pet_id: str | None = None, status: str | None = None, user: CurrentUser = Depends(require_household)
):
    return await db.fetch(
        f"""
        SELECT o.*, c.full_name, {ORDER_ITEMS_SUBQUERY}
        FROM food_orders.orders o
        JOIN food_orders.customers c ON c.customer_id = o.customer_id
        WHERE o.household_id = $1
          AND ($2::uuid IS NULL OR o.pet_id = $2)
          AND ($3::text IS NULL OR o.status = $3)
        ORDER BY o.placed_at DESC
        """,
        household_id,
        pet_id,
        status,
    )


@router.get("/food-orders/orders/{order_id}")
async def get_order(order_id: str, user: CurrentUser = Depends(get_current_user)):
    order = await db.fetchrow(
        f"""
        SELECT o.*, c.full_name, {ORDER_ITEMS_SUBQUERY}
        FROM food_orders.orders o
        JOIN food_orders.customers c ON c.customer_id = o.customer_id
        WHERE o.order_id = $1
        """,
        order_id,
    )
    if not order:
        raise ApiError(404, "Order not found")
    # order_id alone doesn't reveal which household it belongs to until
    # fetched — no {household_id} path segment to check up front here, so
    # the ownership check has to happen after the lookup instead of before.
    if str(order["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this order")
    return order
