#!/usr/bin/env python3

import json
import urllib.request
from pathlib import Path

BASE_URL = "http://127.0.0.1:40943"
WORKSPACE_ID = "ws_33e5179fd174"

TOKEN_FILE = Path.home() / (
    ".config/com.differentai.openwork.dev/"
    "openwork-server-tokens.json"
)

def inspect_schema_definitions(document):
    """Print referenced schemas needed by the orchestrator."""

    components = document.get("components", {})
    schemas = components.get("schemas", {})

    targets = [
        "ModelRef",
        "LocationRef",
        "PromptInput",
    ]

    print("\n=== Controller schema definitions ===")

    for name in targets:
        print(f"\n--- {name} ---")

        schema = schemas.get(name)

        if schema is None:
            print("Not found under components.schemas.")
            continue

        print(json.dumps(schema, indent=2))

    print("\n=== Permission reply operations ===")

    for path, methods in document.get("paths", {}).items():
        if "/permission/" in path and "/reply" in path:
            for method, details in methods.items():
                print(f"\n{method.upper()} {path}")
                print(json.dumps(
                    details.get("requestBody", {}),
                    indent=2
                ))


def main():
    # Read the client token privately.
    credentials = json.loads(TOKEN_FILE.read_text())
    token = credentials["credentials"]["clientToken"]

    url = (
        f"{BASE_URL}/w/{WORKSPACE_ID}"
        "/opencode/doc"
    )

    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        method="GET",
    )

    print("Checking OpenCode API documentation...")

    with urllib.request.urlopen(request, timeout=15) as response:
        content_type = response.headers.get("Content-Type", "")
        content = response.read().decode("utf-8", errors="replace")

    print("HTTP request successful.")
    print("Content type:", content_type)

    try:
        document = json.loads(content)
        inspect_schema_definitions(document)

        paths = document.get("paths", {})
        print("\nRelevant API operations:")

        keywords = (
            "/session",
            "/event",
            "/permission",
        )

        for path, methods in paths.items():
            if any(word in path for word in keywords):
                print(f"\n{path}")

                for method, details in methods.items():
                    if method.lower() in (
                        "get", "post", "put", "patch", "delete"
                    ):
                        print(" ", method.upper())
                        print("  Operation:", details.get(
                            "operationId", "not specified"
                        ))

                        body = details.get("requestBody", {})
                        if body:
                            print("  Request body schema:")
                            print(json.dumps(
                                body, indent=2
                            ))

    except json.JSONDecodeError:
        print("\nThe response was not JSON.")
        print("First 1000 characters:")
        print(content[:1000])

if __name__ == "__main__":
    main()
