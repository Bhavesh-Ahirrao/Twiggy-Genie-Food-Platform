"""Typed domain exceptions shared across REST API and future MCP tools."""

from typing import Any, Dict, List, Optional


class CommerceError(Exception):
    """Base error carrying a machine-readable code, HTTP status, and details."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "COMMERCE_ERROR",
        status_code: int = 400,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class NotFoundError(CommerceError):
    def __init__(self, message: str, *, code: str = "NOT_FOUND", details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message, code=code, status_code=404, details=details)


class ForbiddenError(CommerceError):
    def __init__(self, message: str, *, code: str = "FORBIDDEN", details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message, code=code, status_code=403, details=details)


class ConflictError(CommerceError):
    def __init__(self, message: str, *, code: str = "CONFLICT", details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message, code=code, status_code=409, details=details)


class SafetyViolationError(CommerceError):
    """Raised when dietary, allergen, closed-restaurant, or availability guardrails fail."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SAFETY_VIOLATION",
        status_code: int = 422,
        reasons: Optional[List[str]] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        merged = dict(details or {})
        if reasons is not None:
            merged["reasons"] = reasons
        super().__init__(message, code=code, status_code=status_code, details=merged)


class ConfirmationRequiredError(CommerceError):
    """Raised when explicit user confirmation or > ₹2,000 high-value approval is missing."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "CONFIRMATION_REQUIRED",
        status_code: int = 409,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code, details=details)
