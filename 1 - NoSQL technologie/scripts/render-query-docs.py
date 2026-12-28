"""Synchronize the query section of README.md with the canonical queries.txt."""

import argparse
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
START = "<!-- BEGIN MONGODB QUERIES -->"
END = "<!-- END MONGODB QUERIES -->"


def prose(lines):
    comments = []
    for line in lines.splitlines():
        if not line.startswith("//"):
            continue
        content = line[2:].removeprefix(" ")
        if content == "Příkaz" or content.startswith("==="):
            continue
        comments.append(content)
    return "\n".join(comments).strip()


def render(source):
    parts = re.split(r"^// Dotaz (\d{2})$", source, flags=re.MULTILINE)
    sections = []
    for number, body in zip(parts[1::2], parts[2::2], strict=True):
        prefix, query = body.split(f"// BEGIN QUERY {number}\n", 1)
        code, suffix = query.split(f"// END QUERY {number}", 1)
        language = "javascript"
        if code.startswith("// python "):
            language = "text"
            code = "\n".join(line.removeprefix("// ") for line in code.splitlines())
        sections.append(
            f"### Dotaz {number}\n\n{prose(prefix)}\n\n**Příkaz.**\n\n"
            f"```{language}\n{code.rstrip()}\n```\n\n{prose(suffix)}"
        )
    if not sections:
        raise ValueError("No query sections found")
    return "\n\n".join(sections)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the README does not match queries.txt")
    args = parser.parse_args()
    path = ROOT / "README.md"
    original = path.read_text(encoding="utf-8")
    before, _, remaining = original.partition(START)
    _, end, after = remaining.partition(END)
    if not remaining or not end:
        raise ValueError("Missing query section markers in the README")
    source = (ROOT / "queries.txt").read_text(encoding="utf-8")
    updated = f"{before}{START}\n\n{render(source)}\n\n{END}{after}"
    if args.check:
        if original != updated:
            parser.exit(1, "README query section differs from queries.txt\n")
    elif original != updated:
        path.write_text(updated, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
