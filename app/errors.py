"""Errors a caller can act on. Each has a stable code for programs and a plain message for people."""


class AppError(Exception):
    """A request that cannot be carried out, and why."""

    def __init__(self, code: str, message: str, status: int = 400, *, retry_after: int | None = None) -> None:
        """Create the error.

        Args:
            code: Stable name, such as ALLERGEN_CONFLICT. Never changes once clients use it.
            message: What went wrong, in words a user can be shown.
            status: HTTP status to answer with.
            retry_after: Seconds to wait before trying again, if that would help.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after
