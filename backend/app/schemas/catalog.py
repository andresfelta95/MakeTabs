"""
Public catalog responses (docs/accounts.md, "Access rules").

Items reuse the TabJobOut shape so the frontend library cards (which read
job_id, status, current_step, track) work unchanged. The heavy `tab_data`
field is always null in catalog items: open `GET /tabs/{job_id}` to get it.
"""

from pydantic import BaseModel

from app.schemas.tab import TabJobOut


class CatalogTabsOut(BaseModel):
    items: list[TabJobOut]
    total: int
