import argparse
import sys

from curl_cffi import requests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="JS bundle URL")
    ap.add_argument("--needle", required=True, help="Substring to search for")
    ap.add_argument("--context", type=int, default=300, help="Context chars around hit")
    args = ap.parse_args()

    js = requests.get(args.url, impersonate="chrome120", timeout=60).text
    needle = args.needle
    idx = js.find(needle)
    if idx == -1:
        print("NOT FOUND:", needle)
        return 2

    start = max(0, idx - args.context)
    end = min(len(js), idx + len(needle) + args.context)
    # Windows consoles can have limited encodings; always write UTF-8 safely.
    out = js[start:end].encode("utf-8", errors="replace")
    sys.stdout.buffer.write(out + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
