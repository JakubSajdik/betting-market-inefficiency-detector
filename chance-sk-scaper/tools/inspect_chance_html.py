import re

from curl_cffi import requests


def main() -> int:
    url = "https://chance.sk/"
    html = requests.get(url, impersonate="chrome120", timeout=30).text

    for needle in ("apiGW", "apiGWPort", "getCfg", "cfg", "__NEXT", "runtimeConfig"):
        print("\n==", needle, "==")
        idx = html.find(needle)
        print("found at", idx)
        if idx != -1:
            start = max(0, idx - 300)
            end = min(len(html), idx + 300)
            print(html[start:end])

    # Also list inline scripts (sometimes config is inlined without __NEXT_DATA__).
    inlines = re.findall(r"<script(?![^>]+src=)[^>]*>(.*?)</script>", html, flags=re.DOTALL)
    print("\nInline scripts:", len(inlines))
    for i, s in enumerate(inlines[:6]):
        print("\n-- inline", i, "len", len(s))
        snippet = s.strip().replace("\n", " ")[:500]
        print(snippet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
