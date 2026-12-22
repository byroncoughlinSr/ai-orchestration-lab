"""HTTP helper for OpenWork's gateway (/w/<workspace>/opencode/*).

Sends authenticated requests with clientToken, returns status and JSON,
and redacts credentials before anything is printed or logged.
"""

import http.client
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterator

from scripts.config import GATEWAY_URL, PROJECT_ROOT, TOKEN_FILE, WORKSPACE_ID


class GatewayError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code


class StreamClosed(Exception):
    """The server ended an event stream normally (EOF), not via an error."""


def load_client_token(token_file: Path | None = None) -> str:
    """Load the OpenWork client token without displaying it.

    `token_file` defaults to config.TOKEN_FILE (another machine or install
    can pass its own)."""

    path = token_file or TOKEN_FILE
    if path is None:
        raise GatewayError(
            "OpenWork token file not found: start the OpenWork desktop app "
            "once, or set OPENWORK_TOKEN_FILE."
        )

    try:
        credentials = json.loads(path.read_text())
        token = credentials["credentials"]["clientToken"]

    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise GatewayError(
            "Unable to load OpenWork client credentials."
        ) from exc

    if not isinstance(token, str) or not token.strip():
        raise GatewayError("OpenWork client token is missing.")

    return token


def gateway_url(base_url: str | None = None) -> str:
    """The gateway address: `base_url`, else config.GATEWAY_URL."""

    url = base_url or GATEWAY_URL
    if not url:
        raise GatewayError(
            "OpenWork gateway address not found: start OpenWork, or set "
            "OPENWORK_URL (for example http://127.0.0.1:<port>)."
        )
    return url.rstrip("/")


_workspace_cache: dict[tuple[str, str], str] = {}


def lab_workspace(*, base_url: str | None = None,
                  token_file: Path | None = None) -> str:
    """This project's OpenWork workspace ID: config.WORKSPACE_ID if set
    (OPENWORK_WORKSPACE), else the workspace whose folder is the project
    folder, found with one read-only GET /workspaces and then cached."""

    if WORKSPACE_ID:
        return WORKSPACE_ID
    key = (gateway_url(base_url), str(token_file or TOKEN_FILE))
    if key not in _workspace_cache:
        data = request_root("GET", "workspaces", base_url=base_url,
                            token_file=token_file)
        items = data.get("workspaces", data) if isinstance(data, dict) else data
        match = next(
            (w["id"] for w in items or []
             if isinstance(w, dict) and w.get("id")
             and _same_folder(w.get("path"), PROJECT_ROOT)),
            None,
        )
        if match is None:
            raise GatewayError(
                f"OpenWork has no workspace for {PROJECT_ROOT}: add the folder "
                "as a workspace in OpenWork, or set OPENWORK_WORKSPACE."
            )
        _workspace_cache[key] = match
    return _workspace_cache[key]


def _same_folder(path: Any, folder: Path) -> bool:
    try:
        return isinstance(path, str) and Path(path).resolve() == folder.resolve()
    except OSError:
        return False


def build_url(path: str, *, base_url: str | None = None,
              workspace: str | None = None,
              token_file: Path | None = None) -> str:
    """Build a URL for an OpenCode API endpoint in a workspace (default:
    config.GATEWAY_URL and this project's workspace, see lab_workspace)."""

    path = path.lstrip("/")
    workspace = workspace or lab_workspace(base_url=base_url, token_file=token_file)

    return f"{gateway_url(base_url)}/w/{workspace}/opencode/{path}"


def build_root_url(path: str, *, base_url: str | None = None) -> str:
    """URL of a server-level endpoint (/health, /workspaces, ...)."""

    return f"{gateway_url(base_url)}/{path.lstrip('/')}"


def request(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: int = 15,
    *,
    base_url: str | None = None,
    workspace: str | None = None,
    token_file: Path | None = None,
) -> Any:
    """Send an authenticated request to the OpenCode API of a workspace
    through the OpenWork gateway (defaults: the lab's settings)."""

    return _send(method, build_url(path, base_url=base_url, workspace=workspace,
                                   token_file=token_file),
                 path, body, timeout, load_client_token(token_file))


def request_root(
    method: str,
    path: str,
    timeout: int = 15,
    *,
    base_url: str | None = None,
    token_file: Path | None = None,
) -> Any:
    """Send an authenticated request to a server-level gateway endpoint
    (/health, /whoami, /workspaces, /workspace/<id>/mcp)."""

    return _send(method, build_root_url(path, base_url=base_url), path, None,
                 timeout, load_client_token(token_file))


def _send(method: str, url: str, path: str, body: dict[str, Any] | None,
          timeout: int, token: str) -> Any:

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    data = None

    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    http_request = urllib.request.Request(
        url=url,
        data=data,
        headers=headers,
        method=method.upper(),
    )

    try:
        with urllib.request.urlopen(
            http_request,
            timeout=timeout,
        ) as response:
            content = response.read()
            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

    except urllib.error.HTTPError as exc:
        raise GatewayError(
            f"OpenWork returned HTTP {exc.code} "
            f"for {method} {path}.",
            status_code=exc.code,
        ) from None

    except urllib.error.URLError:
        raise GatewayError(
            "Could not connect to the OpenWork gateway."
        ) from None

    except TimeoutError:
        raise GatewayError(
            "The OpenWork gateway request timed out."
        ) from None

    if not content:
        return None

    if "application/json" not in content_type:
        raise GatewayError(
            f"Expected JSON from {path}, "
            f"but received {content_type or 'unknown content type'}."
        )

    try:
        return json.loads(content.decode("utf-8"))

    except (json.JSONDecodeError, UnicodeDecodeError):
        raise GatewayError(
            f"OpenWork returned invalid JSON for {path}."
        ) from None


def listen_events(
    path: str = "event",
    timeout: int = 60,
    *,
    base_url: str | None = None,
    workspace: str | None = None,
    token_file: Path | None = None,
) -> Iterator[dict[str, Any]]:
    """Listen to a Server-Sent Events stream through OpenWork.

    Yields {"id", "type", "data"} dicts. When the server ends the stream
    normally, raises StreamClosed; timeouts and connection failures raise
    GatewayError. Neither message ever contains the client token. This
    server sends no SSE `id:` lines, so Last-Event-ID resume is not
    possible: a reconnect starts fresh.
    """

    token = load_client_token(token_file)

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "text/event-stream",
    }

    http_request = urllib.request.Request(
        url=build_url(path, base_url=base_url, workspace=workspace,
                      token_file=token_file),
        headers=headers,
        method="GET",
    )

    try:
        response = urllib.request.urlopen(
            http_request,
            timeout=timeout,
        )

    except urllib.error.HTTPError as exc:
        raise GatewayError(
            f"OpenWork returned HTTP {exc.code} "
            f"for GET {path}.",
            status_code=exc.code,
        ) from None

    except urllib.error.URLError:
        raise GatewayError(
            "Could not connect to the OpenWork event stream."
        ) from None

    except TimeoutError:
        raise GatewayError(
            "The OpenWork event stream connection timed out."
        ) from None

    with response:
        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "text/event-stream" not in content_type:
            raise GatewayError(
                "Expected an event stream, but received "
                f"{content_type or 'unknown content type'}."
            )

        event_type = None
        event_id = None
        data_lines = []

        lines = iter(response)

        while True:
            try:
                raw_line = next(lines)
            except StopIteration:
                raise StreamClosed(
                    f"The server closed the event stream for GET {path}."
                ) from None
            except TimeoutError:
                raise GatewayError(
                    f"The OpenWork event stream for GET {path} timed out."
                ) from None
            except (OSError, http.client.HTTPException) as exc:
                raise GatewayError(
                    f"The OpenWork event stream for GET {path} failed: "
                    f"{type(exc).__name__}."
                ) from None

            line = raw_line.decode("utf-8").rstrip("\r\n")

            # A blank line marks the end of an SSE event.
            if not line:
                if event_type or event_id or data_lines:
                    raw_data = "\n".join(data_lines)

                    try:
                        parsed_data = json.loads(raw_data)
                    except json.JSONDecodeError:
                        parsed_data = None

                    yield {
                        "id": (
                            parsed_data.get("id")
                            if isinstance(parsed_data, dict)
                            else event_id
                        ),
                        "type": (
                            parsed_data.get("type")
                            if isinstance(parsed_data, dict)
                            else event_type
                        ),
                        # The v2 stream (/api/event) puts the payload in
                        # `data`; the older stream (/event) uses `properties`.
                        "data": (
                            (
                                parsed_data["data"]
                                if "data" in parsed_data
                                else parsed_data.get("properties")
                            )
                            if isinstance(parsed_data, dict)
                            else raw_data
                        ),
                    }

                event_type = None
                event_id = None
                data_lines = []
                continue

            # Ignore SSE comment lines.
            if line.startswith(":"):
                continue

            field, separator, value = line.partition(":")

            if not separator:
                value = ""
            elif value.startswith(" "):
                value = value[1:]

            if field == "event":
                event_type = value
            elif field == "id":
                event_id = value
            elif field == "data":
                data_lines.append(value)
            # `retry` is ignored: this server never sends it, and the
            # reconnect delay is chosen by the caller.


def health_check() -> Any:
    """Check OpenCode health through the OpenWork gateway."""

    return request("GET", "global/health")
