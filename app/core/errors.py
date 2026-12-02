"""Bentuk respons galat yang seragam: {"message": "..."}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


async def handle_http_error(request: Request, error: HTTPException) -> JSONResponse:
    return JSONResponse({"message": error.detail}, error.status_code, headers=error.headers)


async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    fields = sorted({str(item["loc"][1]) for item in error.errors() if len(item["loc"]) > 1})
    return JSONResponse({"message": "Data yang dikirim tidak valid.", "fields": fields}, 422)


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    content = {"message": error.message}
    if error.fields:
        content["fields"] = list(error.fields)
    return JSONResponse(content, error.status_code)


async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    logger.error("Galat tidak terduga pada %s", request.url.path, exc_info=error)
    return JSONResponse({"message": "Terjadi kesalahan server."}, 500)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, handle_http_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
