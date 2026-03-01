from fastapi import APIRouter

from routes.token import router as token_router
from routes.ws import router as ws_router

router = APIRouter()
router.include_router(token_router)
router.include_router(ws_router)
