#!/usr/bin/env python3
"""portlock - one program, one port. A tiny port registry for machines where many
agents / terminals start local servers at the same time.

Why: when several AI coding agents each pick "a free-looking port" for http.server,
they collide. On Windows a second Python http.server can even bind a port that is
already in use and silently steal the traffic. portlock hands out ports by *name*:
the same name always gets the same port, ports come from per-category ranges, a port
that something is listening on is never handed out, and `serve` binds exclusively.

    portlock claim   --name docs-preview --cat dev [--owner agent-1]   # prints the port
    portlock serve   --name docs-preview --cat dev --dir ./site [--nocache]
    portlock release --name docs-preview
    portlock list | doctor | ranges

Registry: $PORTLOCK_FILE or ~/.portlock/registry.json. Single file, Python 3.8+, stdlib only.
"""
import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path

__version__ = "1.0.0"

REG = Path(os.environ.get("PORTLOCK_FILE") or (Path.home() / ".portlock" / "registry.json"))
LOCK = REG.with_suffix(".lock")

# category -> (first, last, description). Override by editing "ranges" in the registry file.
DEFAULT_RANGES = {
    "core":    (8080, 8099, "fixed infrastructure (gateways, reverse proxies)"),
    "project": (8100, 8399, "long-running project services, one port per project"),
    "ai":      (8400, 8479, "model servers and their receivers"),
    "tool":    (8600, 8699, "dashboards and admin tools"),
    "dev":     (8700, 8899, "throw-away dev previews - release when done"),
}


def _now():
    return time.strftime("%Y-%m-%d %H:%M")


def _lock():
    t0 = time.time()
    REG.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            return os.open(str(LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if time.time() - t0 > 8:          # stale lock from a crashed process
                try:
                    os.remove(str(LOCK))
                except OSError:
                    pass
            time.sleep(0.05)


def _unlock(fd):
    os.close(fd)
    try:
        os.remove(str(LOCK))
    except OSError:
        pass


def load():
    if REG.exists():
        try:
            return json.loads(REG.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"ranges": {k: {"from": v[0], "to": v[1], "desc": v[2]} for k, v in DEFAULT_RANGES.items()}, "items": []}


def save(d):
    REG.parent.mkdir(parents=True, exist_ok=True)
    tmp = REG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(REG))


def ranges(d):
    return {k: (v["from"], v["to"], v.get("desc", "")) for k, v in d.get("ranges", {}).items()} or DEFAULT_RANGES


def listening(port):
    """True if something accepts connections on the port (no admin rights needed)."""
    for host in ("127.0.0.1", "::1"):
        try:
            s = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.25)
            r = s.connect_ex((host, port))
            s.close()
            if r == 0:
                return True
        except Exception:
            pass
    return False


def claim(name, cat="dev", want=None, owner="", path="", note=""):
    """Return (port, is_new). The same name always returns the same port."""
    fd = _lock()
    try:
        d = load()
        rg = ranges(d)
        if cat not in rg:
            raise SystemExit("category must be one of: " + ", ".join(rg))
        for it in d["items"]:
            if it["name"] == name:
                if owner:
                    it["owner"] = owner
                it["ts"] = _now()
                save(d)
                return it["port"], False
        used = {it["port"] for it in d["items"]}
        lo, hi, _ = rg[cat]
        for p in ([want] if want else []) + list(range(lo, hi + 1)):
            if p in used or listening(p):
                continue
            d["items"].append({"name": name, "cat": cat, "port": p, "path": path, "note": note, "owner": owner, "ts": _now()})
            save(d)
            return p, True
        raise SystemExit("no free port left in category: " + cat)
    finally:
        _unlock(fd)


def release(name):
    fd = _lock()
    try:
        d = load()
        n0 = len(d["items"])
        d["items"] = [it for it in d["items"] if it["name"] != name]
        save(d)
        return n0 - len(d["items"])
    finally:
        _unlock(fd)


def serve(name, cat, dirpath, nocache=False, owner=""):
    import functools
    import http.server
    import socketserver

    port, _ = claim(name, cat, owner=owner or "serve", path=dirpath)

    class H(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            if nocache:
                self.send_header("Cache-Control", "no-store, max-age=0")
            super().end_headers()

        def log_message(self, *a):
            pass

    class S(socketserver.ThreadingTCPServer):
        allow_reuse_address = False
        daemon_threads = True

        def server_bind(self):
            if os.name == "nt":   # nobody can steal this port, and we cannot steal one either
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    with S(("127.0.0.1", port), functools.partial(H, directory=dirpath)) as srv:
        print("http://127.0.0.1:%d/  <-  %s  [%s]" % (port, name, dirpath), flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


def cmd_list():
    d = load()
    print("%-5s %-8s %-8s %-26s %s" % ("PORT", "CAT", "STATE", "NAME", "OWNER / NOTE"))
    for it in sorted(d["items"], key=lambda x: x["port"]):
        print("%-5d %-8s %-8s %-26s %s %s" % (it["port"], it["cat"], "running" if listening(it["port"]) else "-",
                                              it["name"], it.get("owner", ""), it.get("note", "")))


def cmd_doctor():
    bad = 0
    for it in sorted(load()["items"], key=lambda x: x["port"]):
        if it["cat"] == "dev" and not listening(it["port"]):
            print("idle: %d %s (dev server not running) -> portlock release --name \"%s\"" % (it["port"], it["name"], it["name"]))
            bad += 1
    print("done, %d idle dev ports" % bad)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="portlock", description="one program, one port")
    ap.add_argument("--version", action="version", version=__version__)
    sp = ap.add_subparsers(dest="c")
    for n in ("claim", "serve"):
        s = sp.add_parser(n)
        s.add_argument("--name", required=True)
        s.add_argument("--cat", default="dev")
        s.add_argument("--owner", default="")
        if n == "claim":
            s.add_argument("--want", type=int)
            s.add_argument("--path", default="")
            s.add_argument("--note", default="")
        else:
            s.add_argument("--dir", required=True)
            s.add_argument("--nocache", action="store_true")
    s = sp.add_parser("release")
    s.add_argument("--name", required=True)
    for n in ("list", "doctor", "ranges"):
        sp.add_parser(n)
    a = ap.parse_args(argv)
    if a.c == "claim":
        print(claim(a.name, a.cat, a.want, a.owner, a.path, a.note)[0])
    elif a.c == "serve":
        serve(a.name, a.cat, a.dir, a.nocache, a.owner)
    elif a.c == "release":
        print("released %d" % release(a.name))
    elif a.c == "list":
        cmd_list()
    elif a.c == "doctor":
        cmd_doctor()
    elif a.c == "ranges":
        for k, v in ranges(load()).items():
            print("%-8s %d-%d  %s" % (k, v[0], v[1], v[2]))
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())