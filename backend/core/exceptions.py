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
    """Domain rule violation (e.g. insufficient stock). Maps to 400.

    Purpose: Raised by the stock service when a request is well-formed but breaks a rule.

    Why: Clients need a stable machine-readable code (e.g. "insufficient_stock") separate from the
    human message, so the UI can react to specific errors.

    How: A DRF APIException with status 400 that remembers `error_code`, which api_exception_handler
    puts into the error envelope.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "business_rule_violation"
    default_detail = "Business rule violated."

    def __init__(self, detail=None, code=None):
        """Store the message/details and the error code (defaults to business_rule_violation)."""
        super().__init__(detail, code)
        self.error_code = code or self.default_code


class ConflictError(exceptions.APIException):
    """Purpose: 409 Conflict: the request is valid but clashes with existing data.

    Why: Deleting a product, warehouse or supplier that stock movements still reference must fail
    clearly, not with a 500 database error.

    How: api_exception_handler converts Django's ProtectedError into this exception.
    """

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "Conflict."


def _first_message(detail):
    """Return the first human-readable message inside a DRF error detail.

    Purpose: Fill the envelope's `message` with one readable sentence.

    Why: DRF error details can be nested lists and dicts, e.g. {"sku": ["Already in use."]}.

    How: Recursively takes the first list item or dict value; field errors are prefixed with the
    field name ("sku: Already in use."), general errors are not.
    """
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    if isinstance(detail, dict) and detail:
        key, value = next(iter(detail.items()))
        msg = _first_message(value)
        return msg if key in ("non_field_errors", "detail") else f"{key}: {msg}"
    return str(detail)


def api_exception_handler(exc, context):
    """Turn every API error into {"error": {"code", "message", "details"}}.

    Purpose: Registered as REST_FRAMEWORK["EXCEPTION_HANDLER"]; DRF calls it for any exception
    raised in a view.

    Why: One predictable error shape lets the frontend handle all errors in one place (lib/api.ts
    turns it into ApiError).

    How:
      1. Convert Django exceptions (ValidationError, Http404, PermissionDenied,
         ProtectedError) into their DRF equivalents.
      2. Let DRF's default handler build the response (status code, headers).
      3. Reshape the body into the envelope, keeping DRF's headers (Retry-After, ...).
    Unknown exceptions return None, so Django produces a normal 500.
    """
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
