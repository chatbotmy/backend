"""Pemeriksaan kesiapan layanan."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


class HealthStatus(BaseModel):
    database: Literal["Online", "Offline"]


@router.get("/health", responses={503: {"model": HealthStatus}})
def health(response: Response, db: Session = Depends(get_db)) -> HealthStatus:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Database tidak dapat dihubungi")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthStatus(database="Offline")
    return HealthStatus(database="Online")
