"""Cairn error type and stable error codes."""


class CairnError(Exception):
    """An error with a stable machine-readable code."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code

    def to_dict(self):
        return {"code": self.code, "message": self.message}
