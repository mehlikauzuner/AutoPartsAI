
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.warehouse import store

router = APIRouter()


class LayoutUpdate(BaseModel):
    rack_count: int
    levels: int
    slots: int


class RackRename(BaseModel):
    name: str


class ItemCreate(BaseModel):
    rack_id: int
    level: int
    slot: int
    barcode: str = ""
    oem: str = ""
    name: str = ""
    brand: str = ""
    qty: int = 1
    note: str = ""
    min_qty: int = 0


class ItemMove(BaseModel):
    rack_id: int
    level: int
    slot: int


class CodeMatch(BaseModel):
    codes: list[str] = Field(default_factory=list)


def handle_error(error: Exception):
    if isinstance(error, KeyError):
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
    if isinstance(error, store.WarehouseError):
        raise HTTPException(status_code=422, detail=str(error))
    raise error


@router.get("/warehouse/layout")
def get_layout():
    layout = store.get_layout()
    layout["summary"] = store.stock_summary()
    return layout


@router.put("/warehouse/layout")
def set_layout(data: LayoutUpdate):
    try:
        return store.set_layout(data.rack_count, data.levels, data.slots)
    except store.WarehouseError as error:
        handle_error(error)


@router.patch("/warehouse/racks/{rack_id}")
def rename_rack(rack_id: int, data: RackRename):
    try:
        return store.rename_rack(rack_id, data.name)
    except (KeyError, store.WarehouseError) as error:
        handle_error(error)


@router.get("/warehouse/items")
def list_items(q: str = "", low: bool = False):
    return store.list_items(query=q, low_only=low)


@router.post("/warehouse/items")
def add_item(data: ItemCreate):
    try:
        return store.add_item(**data.model_dump())
    except store.WarehouseError as error:
        handle_error(error)


@router.patch("/warehouse/items/{item_id}")
def update_item(item_id: int, changes: dict[str, Any]):
    reason = changes.pop("reason", "")
    try:
        return store.update_item(item_id, changes, reason)
    except (KeyError, store.WarehouseError) as error:
        handle_error(error)


@router.post("/warehouse/items/{item_id}/move")
def move_item(item_id: int, data: ItemMove):
    try:
        return store.move_item(item_id, data.rack_id, data.level, data.slot)
    except (KeyError, store.WarehouseError) as error:
        handle_error(error)


@router.delete("/warehouse/items/{item_id}")
def delete_item(item_id: int):
    try:
        store.delete_item(item_id)
        return {"success": True}
    except KeyError as error:
        handle_error(error)


@router.get("/warehouse/barcode/{code}")
def find_barcode(code: str):
    return store.find_by_barcode(code)


@router.get("/warehouse/movements")
def get_movements(limit: int = 30):
    return store.list_movements(limit=limit)


@router.get("/warehouse/empty-slot")
def empty_slot(rack_id: int | None = None):
    return store.first_empty_slot(rack_id=rack_id)


@router.post("/warehouse/match")
def match_codes(data: CodeMatch):
    return store.match_codes(data.codes)


@router.get("/warehouse/summary")
def stock_summary():
    return store.stock_summary()
