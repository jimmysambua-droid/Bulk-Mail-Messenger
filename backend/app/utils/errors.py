"""Errors that carry a message written for the person using the app."""


class AppError(Exception):
    status = 400
    code = "invalid_request"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.status = status or self.status


class NotFound(AppError):
    status = 404
    code = "not_found"


class Conflict(AppError):
    status = 409
    code = "conflict"


class NotConnected(AppError):
    """No account is connected, or its sign-in no longer works."""

    status = 409
    code = "not_connected"


class ServiceError(AppError):
    """Microsoft or Google refused the request or could not be reached."""

    status = 502
    code = "service_error"


class Unreachable(ServiceError):
    """The request never reached the service, so it certainly had no effect."""

    code = "unreachable"


class RateLimited(ServiceError):
    status = 429
    code = "rate_limited"

    def __init__(self, message: str, retry_after: float = 60):
        super().__init__(message)
        self.retry_after = retry_after
