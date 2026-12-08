"""HTTP boundary for source clients."""

from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


class HttpClient(Protocol):
    def get(self, url: str) -> Response: ...


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(  # type: ignore[override]
        self, req: Request, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> None:
        return None


class UrllibHttpClient:
    """Make GET requests without following redirects."""

    def __init__(self, timeout: float = 30) -> None:
        self.timeout = timeout
        self._opener = build_opener(_NoRedirect())

    def get(self, url: str) -> Response:
        try:
            with self._opener.open(url, timeout=self.timeout) as result:
                return Response(result.status, dict(result.headers.items()), result.read())
        except HTTPError as error:
            return Response(error.code, dict(error.headers.items()), error.read())
        except URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise TimeoutError from error
            raise ConnectionError from error
