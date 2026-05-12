# V42 Guided Capture Inspector Shutdown Fix

## Problem

`start-guided-capture --inspector` successfully saved `workspace/dom/guided_capture_session.json`, but after the user closed the browser or Playwright Inspector, Playwright could leave an internal protocol task that raised:

```text
Task exception was never retrieved
TargetClosedError: Channel.send: Target page, context or browser has been closed
```

This was not a failed capture; it was shutdown noise caused by `page.pause()` / Inspector teardown.

## Fix

The guided-capture runtime now:

1. Installs a command-scoped asyncio exception handler before launching Playwright.
2. Keeps that handler active until `asyncio.run` finishes tearing down the short-lived loop.
3. Consumes expected exceptions from the `page.pause()` task.
4. Adds a narrow `asyncio` logger filter for only the known Playwright target-closed shutdown record.
5. Continues to delegate all unrelated asyncio errors to the previous/default exception handler.

## Commands

Recommended normal capture:

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
```

Optional Inspector capture:

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace --inspector
```

The session file is written to:

```text
workspace/dom/guided_capture_session.json
```

## Compatibility

This change does not modify locator materialization, page-object generation, strict reuse, page-method ownership, embedding-safe indexing, or page contract guards.
