"""
Public catalog — what guests can browse and play (docs/accounts.md, "Access rules").
Owner: backend-access.

GET /catalog/tabs       — finished tabs, newest first
GET /catalog/chiptunes  — finished chiptunes, newest first
"""

from fastapi import APIRouter

router = APIRouter(prefix="/catalog", tags=["catalog"])
