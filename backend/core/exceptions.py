"""Consistent error envelope for every API error.

{"error": {"code": "<machine_code>", "message": "<human text>", "details": {...}}}

``code`` is stable for programs to check (e.g. "insufficient_stock"), ``message`` is
a readable sentence for the UI, and ``details`` holds per-field validation errors.
"""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler


class BusinessRuleError(exceptions.APIException):
    """Domain rule violation (e.g. insufficient stock). Maps to 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "business_rule_violation"
    default_detail = "Business rule violated."

    def __init__(self, detail=None, code=None):
        super().__init__(detail, code)
        self.error_code = code or self.default_code


# 409: the request is valid but conflicts with existing data (e.g. deleting a
# product that stock movements still reference).
class ConflictError(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "Conflict."


# DRF errors can be nested lists/dicts; dig out the first message for the summary.
def _first_message(detail):
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    if isinstance(detail, dict) and detail:
        key, value = next(iter(detail.items()))
        msg = _first_message(value)
        return msg if key in ("non_field_errors", "detail") else f"{key}: {msg}"
    return str(detail)


# Registered as REST_FRAMEWORK["EXCEPTION_HANDLER"]. DRF calls it for any exception
# raised in a view. Step 1: convert Django's own exceptions into DRF ones.
def api_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(
            exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        )
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    # on_delete=PROTECT blocked a delete -> a clear 409 instead of a 500.
    elif isinstance(exc, ProtectedError):
        exc = ConflictError(
            "This record is referenced by stock movements and cannot be deleted. "
            "Deactivate it instead."
        )

    # Step 2: let DRF build its default response (status code, headers like Retry-After).
    response = exception_handler(exc, context)
    if response is None:
        return None  # let Django turn it into a 500

    # Step 3: reshape the body into our envelope.
    if isinstance(exc, exceptions.ValidationError):
        code = "validation_error"
        details = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        message = _first_message(exc.detail)
    else:
        # Other errors: prefer our explicit error_code, else DRF's code (e.g. "not_found").
        codes = exc.get_codes() if hasattr(exc, "get_codes") else None
        code = getattr(exc, "error_code", None) or (
            codes if isinstance(codes, str) else getattr(exc, "default_code", "error")
        )
        detail = getattr(exc, "detail", None)
        details = detail if isinstance(detail, dict) else None
        message = _first_message(detail) if detail is not None else str(exc)

    return Response(
        {"error": {"code": code, "message": message, "details": details}},
        status=response.status_code,
        # Keep DRF's headers (e.g. Retry-After on 429, WWW-Authenticate on 401).
        headers={k: v for k, v in response.items()},
    )
