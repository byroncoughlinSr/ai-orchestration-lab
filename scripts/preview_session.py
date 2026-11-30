import json

from scripts.sessions import build_session_payload
from scripts.gateway import build_url


def main():
    payload = build_session_payload()

    print("Session creation request preview")
    print("--------------------------------")

    print("Endpoint:")
    print(build_url("api/session"))

    print("\nRequest body:")
    print(json.dumps(payload, indent=2))

    print("\nDry run completed.")
    print("No session was created.")


if __name__ == "__main__":
    main()
