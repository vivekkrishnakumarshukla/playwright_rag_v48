# Guided Capture Shutdown Fix

This version fixes the `start-guided-capture` shutdown exception:

```text
Task exception was never retrieved
TargetClosedError: Channel.send: Target page, context or browser has been closed
```

## Root cause

The previous guided capture flow automatically started Playwright Inspector with `page.pause()`. When the user closed the browser window, Playwright could leave an internal protocol task in a closed-page state. The capture JSON was already saved, but asyncio still printed the unhandled `TargetClosedError`.

## Fix

- Normal guided capture now opens a headed Chromium browser without `page.pause()`.
- Playwright Inspector is opt-in with `--inspector`.
- Expected browser/page/context closed errors are treated as normal shutdown for this command.
- The existing guided capture event recording, semantic locator strategy, pageObject materialization, and reusability logic remain unchanged.

## Recommended command

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
```

Close the browser window after completing manual interactions. The command should save:

```text
workspace/dom/guided_capture_session.json
```
