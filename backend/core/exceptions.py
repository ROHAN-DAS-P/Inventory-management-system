"""Consistent error envelope for every API error.

{"error": {"code": "<machine_code>", "message": "<human text>", "details": {...}}}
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


class ConflictError(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "Conflict."


def _first_message(detail):
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    if isinstance(detail, dict) and detail:
        key, value = next(iter(detail.items()))
        msg = _first_message(value)
        return msg if key in ("non_field_errors", "detail") else f"{key}: {msg}"
    return str(detail)


def api_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(
            exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        )
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, ProtectedError):
        exc = ConflictError(
            "This record is referenced by stock movements and cannot be deleted. "
            "Deactivate it instead."
        )

    response = exception_handler(exc, context)
    if response is None:
        return None  # let Django turn it into a 500

    if isinstance(exc, exceptions.ValidationError):
        code = "validation_error"
        details = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        message = _first_message(exc.detail)
    else:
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
        headers={k: v for k, v in response.items()},
    )
