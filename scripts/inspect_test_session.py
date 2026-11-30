import json

from scripts.gateway import request

SESSION_ID = "ses_dec9a9b59ffejcEz9GcjnVfv16"


def main():
    print("Checking session status...")

    result = request(
        "GET",
        f"api/session/{SESSION_ID}",
    )

    print(json.dumps(result, indent=2))

    print("\nChecking session messages...")

    messages = request(
        "GET",
        f"api/session/{SESSION_ID}/message",
    )

    print(json.dumps(messages, indent=2))

    print("\nChecking session history...")

    history = request(
        "GET",
        f"api/session/{SESSION_ID}/history",
    )

    print(json.dumps(history, indent=2))


if __name__ == "__main__":
    main()
