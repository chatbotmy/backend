"""Galat yang dapat dijelaskan ke pengguna. Diubah menjadi respons JSON oleh errors.py."""


class AppError(Exception):
    status_code = 500

    def __init__(self, message: str, *fields: str) -> None:
        super().__init__(message)
        self.message = message
        self.fields = fields


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class InvalidInputError(AppError):
    status_code = 422
