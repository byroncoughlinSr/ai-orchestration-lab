from scripts.gateway import request


def main():
    # Read the OpenCode API specification through OpenWork.
    doc = request("GET", "doc")

    targets = [
        ("POST", "/api/session"),
        ("POST", "/api/session/{sessionID}/permission"),
        (
            "POST",
            "/api/session/{sessionID}/permission/{requestID}/reply",
        ),
        ("GET", "/api/session/{sessionID}/permission"),
        ("POST", "/api/session/{sessionID}/prompt"),
        ("POST", "/api/session/{sessionID}/wait"),
        ("GET", "/api/session/{sessionID}/event"),
        ("GET", "/api/event"),
    ]

    schemas = doc.get("components", {}).get("schemas", {})

    def show_schema(schema, indent=0):
        prefix = " " * indent

        if "$ref" in schema:
            name = schema["$ref"].split("/")[-1]
            print(f"{prefix}Schema reference: {name}")
            if name in schemas:
                show_schema(schemas[name], indent + 2)
            return

        if "type" in schema:
            print(f"{prefix}Type: {schema['type']}")

        # A string that carries JSON (each SSE "data" line).
        if "contentSchema" in schema:
            print(
                f"{prefix}Content ({schema.get('contentMediaType', '')}):"
            )
            show_schema(schema["contentSchema"], indent + 2)

        # A union, e.g. the event types on a stream. List each branch
        # by name and "type" value rather than expanding every one.
        for key in ("anyOf", "oneOf"):
            if key not in schema:
                continue
            print(f"{prefix}One of {len(schema[key])}:")
            for branch in schema[key]:
                ref = branch.get("$ref", "")
                name = ref.split("/")[-1] or "inline"
                target = schemas.get(name, branch)
                tag = target.get("properties", {}).get("type", {})
                values = tag.get("enum") or [tag.get("const")]
                label = ", ".join(str(v) for v in values if v)
                flag = (
                    "  <-- permission"
                    if "permission" in (name + label).lower()
                    else ""
                )
                print(f"{prefix}  - {name}: {label}{flag}")

        if "required" in schema:
            print(f"{prefix}Required: {schema['required']}")

        for name, definition in schema.get("properties", {}).items():
            print(f"{prefix}{name}:")
            show_schema(definition, indent + 2)

        if "enum" in schema:
            print(f"{prefix}Allowed values: {schema['enum']}")

        if "items" in schema:
            print(f"{prefix}Items:")
            show_schema(schema["items"], indent + 2)

    paths = doc.get("paths", {})

    for method, path in targets:
        print(f"\n{'=' * 65}")
        print(f"{method} {path}")
        print("=" * 65)

        operation = paths.get(path, {}).get(method.lower())

        if not operation:
            print("Endpoint not found in specification.")
            continue

        # Inspect URL parameters.
        for parameter in operation.get("parameters", []):
            print(
                f"URL parameter: {parameter.get('name')} "
                f"(location: {parameter.get('in')}, "
                f"required: {parameter.get('required', False)})"
            )

        # Inspect possible responses.
        print("\nResponse formats:")
        for status, response in operation.get("responses", {}).items():
            print(f"HTTP {status}: {response.get('description', '')}")

            # JSON responses, and also streams such as
            # text/event-stream (GET .../event).
            for media_type, media in response.get("content", {}).items():
                response_schema = media.get("schema")

                if not response_schema:
                    continue

                if media_type != "application/json":
                    print(f"    Content type: {media_type}")

                show_schema(response_schema, indent=4)

        request_body = operation.get("requestBody", {})
        content = request_body.get("content", {})
        json_content = content.get("application/json", {})
        schema = json_content.get("schema")

        if schema:
            show_schema(schema)
        else:
            print("No JSON request body schema.")

    print("\nInspection complete. No changes were made.")


if __name__ == "__main__":
    main()
