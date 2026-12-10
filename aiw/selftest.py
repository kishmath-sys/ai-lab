"""Check that each AI tool is installed and answers. Run:  python -m aiw.selftest   (add --sign-in to test sign-ins)"""
import sys

from .server import selftest


def main():
    ping = "--sign-in" in sys.argv
    results = selftest(ping)
    ok = True
    for key, r in results.items():
        mark = "OK  " if r["ok"] else "FIX "
        ok = ok and r["ok"]
        print(f"  {mark} {r['label']:<12} {r['detail']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
