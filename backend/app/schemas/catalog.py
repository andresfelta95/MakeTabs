"""
Public catalog responses (docs/accounts.md, "Access rules").

Items reuse the TabJobOut / ChiptuneJobOut shapes so the frontend library
cards (which read job_id, status, current_step, track) work unchanged. The
heavy `tab_data` / `chiptune_data` fields are always null in catalog items:
open `GET /tabs/{job_id}` or `GET /chiptune/{job_id}` to get them.
"""

from pydantic import BaseModel

from app.schemas.chiptune import ChiptuneJobOut
from app.schemas.tab import TabJobOut


class CatalogTabsOut(BaseModel):
    items: list[TabJobOut]
    total: int


class CatalogChiptunesOut(BaseModel):
    items: list[ChiptuneJobOut]
    total: int
