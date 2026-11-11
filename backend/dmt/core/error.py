"""The error every layer raises to say why a request is refused (doc/dmt_impl_api.md#answers).
An api answers { code, data, message }: code 0 is success, a negative code says what kind of refusal."""
from __future__ import annotations

CODE_OK = 0
CODE_INVALID = -1       # the request is wrong: a value missing, of the wrong form
CODE_NOT_FOUND = -2     # what it names does not exist
CODE_CONFLICT = -3      # the state does not allow it now: running, locked, exists already
CODE_REFUSED = -4       # never allowed: a locked plan changed, a write where nothing may be written
CODE_EXTERNAL = -5      # a system outside the tool failed: a database, react-doc, the network


class DmtError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def invalid(message: str) -> DmtError:
    return DmtError(CODE_INVALID, message)


def not_found(message: str) -> DmtError:
    return DmtError(CODE_NOT_FOUND, message)


def conflict(message: str) -> DmtError:
    return DmtError(CODE_CONFLICT, message)


def refused(message: str) -> DmtError:
    return DmtError(CODE_REFUSED, message)


def external(message: str) -> DmtError:
    return DmtError(CODE_EXTERNAL, message)
