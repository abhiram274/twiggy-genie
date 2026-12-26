from __future__ import annotations

import asyncio
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import commerce
from app.auth import get_current_user, resolve_user_from_token
from app.database import get_db
from app.guardrails import GuardrailViolation
from app.models import Dish, GroupOrder, Restaurant, User
from app.order_simulator import event_bus

router = APIRouter(prefix="/api", tags=["commerce"])


def _handle_violation(exc: GuardrailViolation):
    code_map = {
        "NOT_FOUND": 404,
        "EMPTY_CART": 400,
        "CONFIRMATION_REQUIRED": 400,
        "INVALID_CONFIRMATION": 400,
        "CONFIRMATION_USED": 409,
        "CONFIRMATION_INVALIDATED": 409,
        "CONFIRMATION_EXPIRED": 410,
        "INVALID_QUANTITY": 400,
        "HIGH_VALUE_CONFIRMATION_REQUIRED": 428,
        "RESTAURANT_CLOSED": 400,
        "DISH_UNAVAILABLE": 400,
        "DIET_VIOLATION": 422,
        "ALLERGEN_VIOLATION": 422,
        "BUDGET_EXCEEDED": 422,
        "RESTAURANT_MISMATCH": 409,
        "CANNOT_CANCEL": 409,
    }
    raise HTTPException(status_code=code_map.get(exc.code, 400), detail={"code": exc.code, "message": exc.message})


@router.get("/restaurants")
async def api_search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    veg_only: Optional[bool] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta: Optional[int] = None,
    open_only: bool = True,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    results = await commerce.search_restaurants(
        db,
        user,
        city=city,
        cuisine=cuisine,
        query=query,
        veg_only=veg_only,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        open_only=open_only,
    )
    return {"restaurants": results}


@router.get("/restaurants/{restaurant_id}/menu")
async def api_get_menu(
    restaurant_id: str,
    cuisine: Optional[str] = None,
    spice_level: Optional[str] = None,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    query: Optional[str] = None,
    safe_only: bool = True,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.get_menu(
            db,
            user,
            restaurant_id=restaurant_id,
            cuisine=cuisine,
            spice_level=spice_level,
            max_price=max_price,
            max_eta=max_eta,
            query=query,
            safe_only=safe_only,
        )
    except GuardrailViolation as exc:
        _handle_violation(exc)


@router.get("/dishes/search")
async def api_search_dishes(
    city: Optional[str] = None,
    query: Optional[str] = None,
    cuisine: Optional[str] = None,
    spice_level: Optional[str] = None,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    min_rating: Optional[float] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    dishes = await commerce.search_dishes(
        db, user, city=city, query=query, cuisine=cuisine, spice_level=spice_level,
        max_price=max_price, max_eta=max_eta, min_rating=min_rating,
    )
    return {"dishes": dishes}


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=0, le=20)


@router.get("/cart")
async def api_view_cart(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await commerce.view_cart(db, user)


@router.post("/cart/add")
async def api_add_to_cart(
    body: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.add_to_cart(db, user, dish_id=body.dish_id, quantity=body.quantity)
    except GuardrailViolation as exc:
        _handle_violation(exc)


@router.put("/cart/item")
async def api_update_cart(
    body: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.update_cart_quantity(db, user, dish_id=body.dish_id, quantity=body.quantity)
    except GuardrailViolation as exc:
        _handle_violation(exc)


@router.delete("/cart")
async def api_clear_cart(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await commerce.clear_cart(db, user)


@router.post("/orders/preview")
async def api_preview_order(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await commerce.preview_order(db, user)
    except GuardrailViolation as exc:
        _handle_violation(exc)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    extra_confirm: bool = False


@router.post("/orders/place")
async def api_place_order(
    body: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.place_order(db, user, confirmation_id=body.confirmation_id, extra_confirm=body.extra_confirm)
    except GuardrailViolation as exc:
        _handle_violation(exc)


@router.get("/orders")
async def api_list_orders(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"orders": await commerce.list_orders(db, user)}


@router.get("/orders/{order_id}")
async def api_track_order(order_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await commerce.track_order(db, user, order_id=order_id)
    except GuardrailViolation as exc:
        _handle_violation(exc)


@router.post("/orders/{order_id}/cancel")
async def api_cancel_order(order_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        return await commerce.cancel_order(db, user, order_id=order_id)
    except GuardrailViolation as exc:
        _handle_violation(exc)


@router.get("/orders/stream/live")
async def api_order_stream(token: str = Query(...), db: AsyncSession = Depends(get_db)):
    """SSE endpoint pushing live order status transitions (G3)."""
    user = await resolve_user_from_token(token, db)
    queue = event_bus.subscribe(user.id)

    async def event_generator():
        try:
            yield "data: {\"type\": \"connected\"}\n\n"
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(user.id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# Bonus: Group Orders via shared link
def _group_order_payload(grp: GroupOrder) -> dict:
    items = grp.items or []
    rest_id = items[0]["restaurant_id"] if items else None
    rest_name = items[0]["restaurant_name"] if items else None
    total = sum(int(it.get("price", 0)) * int(it.get("quantity", 1)) for it in items)
    return {
        "group_id": grp.id,
        "share_url": f"/?group={grp.id}",
        "city": grp.city,
        "restaurant_id": rest_id,
        "restaurant_name": rest_name,
        "total": total,
        "items": items,
    }


@router.post("/group-orders")
async def create_group_order(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    code = f"grp_{secrets.token_hex(4)}"
    grp = GroupOrder(id=code, creator_user_id=user.id, city=user.city, items=[])
    db.add(grp)
    await db.commit()
    return _group_order_payload(grp)


@router.get("/group-orders/{group_id}")
async def get_group_order(group_id: str, db: AsyncSession = Depends(get_db)):
    grp = (await db.execute(select(GroupOrder).where(GroupOrder.id == group_id))).scalar_one_or_none()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    return _group_order_payload(grp)


@router.get("/group-orders/{group_id}/restaurants")
async def get_group_order_restaurants(
    group_id: str,
    query: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    grp = (await db.execute(select(GroupOrder).where(GroupOrder.id == group_id))).scalar_one_or_none()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    rows = (
        await db.execute(
            select(Restaurant)
            .where(Restaurant.city == grp.city, Restaurant.is_open.is_(True))
            .order_by(Restaurant.rating.desc())
        )
    ).scalars().all()
    q = (query or "").strip().lower()
    restaurants = []
    for r in rows:
        if q and q not in r.name.lower() and q not in r.cuisine.lower():
            continue
        restaurants.append({
            "id": r.id,
            "name": r.name,
            "cuisine": r.cuisine,
            "rating": r.rating,
            "price_band": r.price_band,
            "open_hours": r.open_hours,
        })
    return {"restaurants": restaurants}


@router.get("/group-orders/{group_id}/dishes")
async def get_group_order_dishes(
    group_id: str,
    query: Optional[str] = None,
    restaurant_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    grp = (await db.execute(select(GroupOrder).where(GroupOrder.id == group_id))).scalar_one_or_none()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.city == grp.city, Restaurant.is_open.is_(True), Dish.is_available.is_(True))
    )
    if restaurant_id:
        stmt = stmt.where(Restaurant.id == restaurant_id)
    rows = (await db.execute(stmt.limit(200))).all()
    q = (query or "").strip().lower()
    dishes = []
    for dish, rest in rows:
        if q and q not in dish.name.lower() and q not in rest.name.lower() and q not in rest.cuisine.lower():
            continue
        dishes.append({
            "id": dish.id,
            "name": dish.name,
            "price": dish.price,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "spice_level": dish.spice_level,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "cuisine": rest.cuisine,
        })
        if len(dishes) >= 40:
            break
    return {"dishes": dishes}


class GroupAddItem(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=10)
    added_by: str = "Friend"


@router.post("/group-orders/{group_id}/add")
async def add_to_group_order(group_id: str, body: GroupAddItem, db: AsyncSession = Depends(get_db)):
    grp = (await db.execute(select(GroupOrder).where(GroupOrder.id == group_id))).scalar_one_or_none()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    row = (
        await db.execute(
            select(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id).where(Dish.id == body.dish_id)
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Dish not found")
    dish, rest = row
    if not rest.is_open:
        raise HTTPException(status_code=400, detail="Restaurant is closed")
    items = list(grp.items or [])
    if items and items[0]["restaurant_id"] != rest.id:
        raise HTTPException(
            status_code=409,
            detail=f"Group cart is locked to {items[0]['restaurant_name']}. Clear group cart first to switch restaurants.",
        )
    added_by = (body.added_by or "Friend").strip() or "Friend"
    merged = False
    for it in items:
        if it["dish_id"] == dish.id and it["added_by"].lower() == added_by.lower():
            it["quantity"] = min(10, int(it["quantity"]) + body.quantity)
            merged = True
            break
    if not merged:
        items.append({
            "added_by": added_by,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "price": dish.price,
            "quantity": body.quantity,
        })
    grp.items = items
    await db.commit()
    return _group_order_payload(grp)


@router.delete("/group-orders/{group_id}/items/{index}")
async def remove_from_group_order(group_id: str, index: int, db: AsyncSession = Depends(get_db)):
    grp = (await db.execute(select(GroupOrder).where(GroupOrder.id == group_id))).scalar_one_or_none()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    items = list(grp.items or [])
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="Group item not found")
    items.pop(index)
    grp.items = items
    await db.commit()
    return _group_order_payload(grp)


@router.delete("/group-orders/{group_id}/clear")
async def clear_group_order(group_id: str, db: AsyncSession = Depends(get_db)):
    grp = (await db.execute(select(GroupOrder).where(GroupOrder.id == group_id))).scalar_one_or_none()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    grp.items = []
    await db.commit()
    return _group_order_payload(grp)
