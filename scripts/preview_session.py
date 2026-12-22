import json

from scripts.sessions import build_session_payload
from scripts.config import GATEWAY_URL, WORKSPACE_ID


def main():
    payload = build_session_payload()

    print("Session creation request preview")
    print("--------------------------------")

    print("Endpoint:")
    # Shown without contacting OpenWork: the workspace is looked up only
    # when a request is really sent (unless OPENWORK_WORKSPACE is set).
    print(f"{GATEWAY_URL or '<gateway>'}/w/{WORKSPACE_ID or '<lab workspace>'}"
          "/opencode/api/session")

    print("\nRequest body:")
    print(json.dumps(payload, indent=2))

    print("\nDry run completed.")
    print("No session was created.")


if __name__ == "__main__":
    main()
