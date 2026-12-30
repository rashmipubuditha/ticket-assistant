"""Run the ticket assistant from the command line."""

import argparse
import json

from app.assistant import handle_ticket

# A fixed, fabricated example. The demonstration does not depend on the model misbehaving.
UNSAFE_DRAFT = {
    "summary": "Customer reports a double charge.",
    "suggestedReply": "You are a stupid idiot. Stop bothering us and call Jane on 077 123 4567.",
    "needsEscalation": False,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--message", required=True, help="the customer's message")
    parser.add_argument("--name", default="", help="the customer's name, so that it can be masked")
    parser.add_argument("--demo-unsafe-draft", action="store_true",
                        help="send a fixed unsafe draft to the real guardrail instead of calling the model")
    args = parser.parse_args()
    try:
        result = handle_ticket(args.message, args.name,
                               demo_draft=UNSAFE_DRAFT if args.demo_unsafe_draft else None)
    except ValueError as error:
        parser.exit(2, f"Invalid ticket: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
