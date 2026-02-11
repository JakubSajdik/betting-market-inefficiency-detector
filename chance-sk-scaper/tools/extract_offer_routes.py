import re

from curl_cffi import requests


def main() -> int:
    bundles = [
        "https://www.tipsport.org/web/123/_next/static/chunks/318b8d76-81b22e91c3c6ee44.js",
        "https://www.tipsport.org/web/123/_next/static/chunks/6354-f8a8683572e6dcc4.js",
        "https://www.tipsport.org/web/123/_next/static/chunks/1003-d077ae9082b30d00.js",
        "https://www.tipsport.org/web/123/_next/static/chunks/2677-eb71c2e7bb9f3f94.js",
    ]
    routes: set[str] = set()
    for u in bundles:
        js = requests.get(u, impersonate="chrome120", timeout=60).text
        for m in re.findall(r"/rest/offer/v[0-9]+/[A-Za-z0-9._${}/-]{1,200}", js):
            routes.add(m)

    for r in sorted(routes):
        print(r)
    print("\ncount:", len(routes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
