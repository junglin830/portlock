# portlock

**One program, one port.** A tiny local port registry for machines where several AI coding agents (Claude Code, Codex, Cursor...) and terminals start dev servers at the same time.
一個程式一個埠：多個 AI agent 同時開本機預覽伺服器時，不再搶埠、不再蓋掉別人。

## The problem / 為什麼

Every agent picks "a port that looks free" (8000, 8080, 8791...). Two of them pick the same one, and the
preview you are looking at suddenly shows somebody else's project. On Windows it is worse: a second
`python -m http.server` can bind a port that is already taken and **silently steal the traffic** - the first
server never crashes, its requests just stop arriving.

portlock gives ports out **by name**:

- the same name always gets the same port (`docs-preview` is always 8712 on your machine);
- ports come from per-category ranges, so you can tell what a port is for;
- a port that something is already listening on is never handed out;
- `serve` binds exclusively on Windows (`SO_EXCLUSIVEADDRUSE`), so nobody can steal your port and you cannot steal theirs.

## Install / 安裝

```bash
pip install git+https://github.com/junglin830/portlock
portlock --help
```

Or copy the single `portlock.py` - Python 3.8+, standard library only.

## Use / 用法

```bash
portlock claim   --name docs-preview --cat dev --owner agent-1   # prints e.g. 8700 (same every time)
portlock serve   --name docs-preview --cat dev --dir ./site --nocache   # claim + exclusive static server
portlock release --name docs-preview                              # free it when you are done
portlock list                                                     # every registered port and whether it is running
portlock doctor                                                   # dev ports that are registered but idle
portlock ranges
```

Default categories (edit `ranges` in the registry file to change them):

| category | range | meant for |
|---|---|---|
| core | 8080-8099 | fixed infrastructure |
| project | 8100-8399 | long-running project services |
| ai | 8400-8479 | model servers |
| tool | 8600-8699 | dashboards / admin tools |
| dev | 8700-8899 | throw-away previews |

The registry lives in `~/.portlock/registry.json` (override with `PORTLOCK_FILE`). Writes are guarded by a lock file and an atomic replace, so parallel agents are safe.

### Tip for agent instructions (CLAUDE.md / AGENTS.md)

> Never pick a port yourself. Run `portlock serve --name <what-this-is> --cat dev --dir <folder>` and `portlock release --name <what-this-is>` when finished. Close preview servers and headless browsers you started.

## Test

```bash
python tests/test_portlock.py
```

## License

MIT