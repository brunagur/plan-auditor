"""Write the AI memo for the example company once, and save it in data/example_memo.json.

The published app shows this saved memo, so visitors never use the owner's API key.
Run again only when the example files change.

Run:  python make_example_memo.py --env "path/to/.env"
      (or set OPENAI_API_KEY in the environment). The key is read for this one call and never saved.
"""
import argparse
import os
import sys

import ai_memo
import report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", help="a .env file that holds OPENAI_API_KEY")
    args = parser.parse_args()
    if args.env:
        from dotenv import dotenv_values
        key = dotenv_values(args.env).get("OPENAI_API_KEY")
    else:
        key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit("No OPENAI_API_KEY found.")

    result = ai_memo.draft(report.example_review(), key)
    del key
    if result["problems"]:
        print("Draft rejected:")
        print("\n".join("  - " + p for p in result["problems"]))
        print("\nText received:\n" + result["raw"])
        sys.exit(1)
    ai_memo.save(result, report.DATA / "example_memo.json")
    print(f"Saved. Model {result['model']}, tokens {result['tokens']}.\n")
    for text, sources in result["paragraphs"]:
        print(text, "\n   sources:", "; ".join(sources), "\n")


if __name__ == "__main__":
    main()
