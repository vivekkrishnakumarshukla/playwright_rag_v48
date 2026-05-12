from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import orjson
from playwright.async_api import async_playwright
try:
    from playwright.async_api import TargetClosedError
except Exception:  # pragma: no cover - older Playwright compatibility
    TargetClosedError = Exception  # type: ignore[assignment]


def _compute_route_template(url: str) -> str:
    import re
    url = re.sub(r'/\d+(?=/|$)', '/:id', url)
    url = re.sub(r'/[0-9a-fA-F-]{8,}(?=/|$)', '/:id', url)
    return url


_CAPTURE_SCRIPT = r"""
(() => {
  if (window.__ragCaptureInstalled) return;
  window.__ragCaptureInstalled = true;

  function stableCss(el) {
    if (!el || !(el instanceof Element)) return '';
    if (el.id) return `#${CSS.escape(el.id)}`;
    for (const attr of ['data-test','data-testid','data-qa','name','href']) {
      const value = el.getAttribute(attr);
      if (value) {
        if (attr === 'href') return `${el.tagName.toLowerCase()}[href=${JSON.stringify(value)}]`;
        return `${el.tagName.toLowerCase()}[${attr}=${JSON.stringify(value)}]`;
      }
    }
    const parts = [];
    let node = el;
    while (node && node.nodeType === Node.ELEMENT_NODE && parts.length < 6) {
      let selector = node.tagName.toLowerCase();
      const siblings = node.parentElement ? Array.from(node.parentElement.children).filter(child => child.tagName === node.tagName) : [];
      if (siblings.length > 1) selector += `:nth-of-type(${siblings.indexOf(node)+1})`;
      parts.unshift(selector);
      if (node.id) break;
      node = node.parentElement;
    }
    return parts.join(' > ');
  }

  function xpathFor(el) {
    if (!el || !(el instanceof Element)) return '';
    if (el.id) return `//*[@id=${JSON.stringify(el.id)}]`;
    for (const attr of ['data-test','data-testid','data-qa','name','href']) {
      const value = el.getAttribute(attr);
      if (value) return `//${el.tagName.toLowerCase()}[@${attr}=${JSON.stringify(value)}]`;
    }
    const parts = [];
    let node = el;
    while (node && node.nodeType === Node.ELEMENT_NODE) {
      let index = 1;
      let sibling = node.previousElementSibling;
      while (sibling) {
        if (sibling.tagName === node.tagName) index += 1;
        sibling = sibling.previousElementSibling;
      }
      parts.unshift(`${node.tagName.toLowerCase()}[${index}]`);
      node = node.parentElement;
    }
    return '//' + parts.join('/');
  }

  function inferredRole(el) {
    const explicit = el.getAttribute('role');
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'button' || ['submit', 'button', 'reset'].includes(type)) return 'button';
    if (tag === 'a' && el.getAttribute('href')) return 'link';
    if (tag === 'input') return type === 'checkbox' ? 'checkbox' : 'textbox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'select') return 'combobox';
    return '';
  }

  function labelText(el) {
    if (el.labels && el.labels.length) {
      return Array.from(el.labels).map(x => (x.innerText || x.textContent || '').trim()).filter(Boolean).join(' ');
    }
    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      return labelledBy.split(/\s+/).map(id => {
        const ref = document.getElementById(id);
        return ref ? ((ref.innerText || ref.textContent || '').trim()) : '';
      }).filter(Boolean).join(' ');
    }
    return '';
  }

  function summary(el) {
    const text = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    const directText = Array.from(el.childNodes || []).filter(n => n.nodeType === Node.TEXT_NODE).map(n => n.textContent || '').join(' ').replace(/\s+/g, ' ').trim();
    const label = labelText(el);
    const role = inferredRole(el);
    const inputType = (el.getAttribute('type') || '').toLowerCase();
    const testId = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa') || '';
    const accessibleName = (el.getAttribute('aria-label') || label || el.getAttribute('placeholder') || el.getAttribute('title') || directText || text || el.getAttribute('value') || el.getAttribute('name') || el.id || '').replace(/\s+/g, ' ').trim();
    return {
      tag: el.tagName.toLowerCase(),
      role,
      id: el.id || '',
      name: el.getAttribute('name') || '',
      testId,
      inputType,
      href: el.getAttribute('href') || '',
      ariaLabel: el.getAttribute('aria-label') || '',
      accessibleName: accessibleName.slice(0, 160),
      label: label.slice(0, 160),
      title: el.getAttribute('title') || '',
      placeholder: el.getAttribute('placeholder') || '',
      value: typeof el.value === 'string' ? el.value : '',
      text: text.slice(0, 300),
      directText: directText.slice(0, 120),
      outerHTML: (el.outerHTML || '').slice(0, 2000),
      css: stableCss(el),
      xpath: xpathFor(el),
    };
  }

  async function emit(kind, el) {
    if (!el || !(el instanceof Element)) return;
    const payload = {
      kind,
      url: location.href,
      title: document.title,
      routeTemplate: '',
      element: summary(el),
      ts: Date.now(),
    };
    try {
      if (window.captureLocatorEvent) await window.captureLocatorEvent(payload);
    } catch (_) {}
  }

  document.addEventListener('click', (event) => {
    const el = event.target instanceof Element ? event.target.closest('button, a, input, select, textarea, [role="button"], [role="link"], [role="textbox"], [role="combobox"], [data-test], [data-testid], [data-qa]') || event.target : null;
    emit('click', el);
  }, true);

  document.addEventListener('change', (event) => {
    const el = event.target instanceof Element ? event.target : null;
    emit('change', el);
  }, true);

  document.addEventListener('input', (event) => {
    const el = event.target instanceof Element ? event.target : null;
    emit('input', el);
  }, true);
})();
"""


def _is_expected_shutdown_error(exc: BaseException | None) -> bool:
    if exc is None:
        return False
    if isinstance(exc, TargetClosedError):
        return True
    message = str(exc)
    return (
        'Target page, context or browser has been closed' in message
        or 'Browser has been closed' in message
        or 'Connection closed' in message
    )


_ASYNCIO_LOG_FILTER_INSTALLED = False


class _ExpectedPlaywrightShutdownLogFilter(logging.Filter):
    """Suppress asyncio logger noise for normal manual browser shutdown."""

    def filter(self, record: logging.LogRecord) -> bool:  # pragma: no cover - logging integration
        message = record.getMessage()
        expected_markers = (
            'TargetClosedError',
            'Target page, context or browser has been closed',
            'Browser has been closed',
            'Connection closed',
        )
        if 'Task exception was never retrieved' in message and any(marker in message for marker in expected_markers):
            return False
        exc = record.exc_info[1] if record.exc_info else None
        if _is_expected_shutdown_error(exc):
            return False
        return True


def _install_asyncio_shutdown_log_filter() -> None:
    """Install a one-time filter for expected Playwright shutdown log records."""
    global _ASYNCIO_LOG_FILTER_INSTALLED
    if _ASYNCIO_LOG_FILTER_INSTALLED:
        return
    logging.getLogger('asyncio').addFilter(_ExpectedPlaywrightShutdownLogFilter())
    _ASYNCIO_LOG_FILTER_INSTALLED = True


def _consume_expected_task_exception(loop: asyncio.AbstractEventLoop, task: asyncio.Task[Any]) -> None:
    """Retrieve expected Playwright shutdown exceptions from fire-and-forget tasks.

    Playwright Inspector/page.pause can create protocol tasks that complete after
    a user manually closes the browser. Reading the task exception prevents the
    Python runtime from later logging "Task exception was never retrieved" for a
    normal capture shutdown.
    """
    try:
        task.exception()
    except asyncio.CancelledError:
        return
    except BaseException as exc:  # pragma: no cover - defensive around Playwright internals
        if _is_expected_shutdown_error(exc):
            return
        loop.call_exception_handler({
            'message': 'Unhandled guided capture task exception',
            'exception': exc,
            'task': task,
        })


def _install_guided_capture_exception_handler(loop: asyncio.AbstractEventLoop):
    """Install an asyncio exception handler that suppresses expected shutdown noise.

    Do not restore this handler before returning from ``asyncio.run``. The loop is
    short-lived for the CLI command, and Playwright can emit the final
    TargetClosedError while asyncio is already tearing the loop down. Restoring
    the default handler too early is what caused the visible error in inspector
    mode even though the session had been saved successfully.
    """
    previous_exception_handler = loop.get_exception_handler()

    def _guided_capture_exception_handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        exc = context.get('exception')
        message = str(context.get('message') or '')
        if _is_expected_shutdown_error(exc) or _is_expected_shutdown_error(Exception(message)):
            return
        if previous_exception_handler:
            previous_exception_handler(loop, context)
        else:
            loop.default_exception_handler(context)

    loop.set_exception_handler(_guided_capture_exception_handler)
    return previous_exception_handler



async def start_guided_capture_session(
    base_url: str,
    session_path: Path,
    storage_state: str | None = None,
    headless: bool = False,
    timeout_ms: int = 15000,
    inspector: bool = False,
) -> Path:
    """Start a manual browser capture session and write captured events.

    By default this opens only a normal headed Chromium window. Earlier builds
    automatically called ``page.pause()`` to show Playwright Inspector. When the
    user closed the browser, Playwright could leave an internal protocol task
    that printed ``Task exception was never retrieved`` even though capture had
    already succeeded. Inspector is now opt-in, and expected TargetClosedError
    shutdown noise is suppressed for this command.
    """
    session_path.parent.mkdir(parents=True, exist_ok=True)
    captured: list[dict[str, Any]] = []

    loop = asyncio.get_running_loop()
    _install_asyncio_shutdown_log_filter()
    _install_guided_capture_exception_handler(loop)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=headless)
            context_kwargs: dict[str, Any] = {}
            if storage_state:
                context_kwargs['storage_state'] = storage_state
            context = await browser.new_context(**context_kwargs)

            async def _capture_binding(source, payload: dict[str, Any]):
                try:
                    payload = dict(payload or {})
                    payload['routeTemplate'] = _compute_route_template(str(payload.get('url', '')))
                    captured.append(payload)
                except Exception:
                    pass

            await context.expose_binding('captureLocatorEvent', _capture_binding)
            await context.add_init_script(_CAPTURE_SCRIPT)
            page = await context.new_page()
            page.set_default_timeout(timeout_ms)
            await page.goto(base_url)
            await page.bring_to_front()

            session_done = loop.create_future()

            def _resolve_done() -> None:
                if not session_done.done():
                    session_done.set_result(True)

            browser.on('disconnected', lambda: _resolve_done())
            page.on('close', lambda: _resolve_done())

            pause_task: asyncio.Task[Any] | None = None
            if inspector and not headless:
                try:
                    pause_task = asyncio.create_task(page.pause())
                    pause_task.add_done_callback(lambda task: _consume_expected_task_exception(loop, task))
                except Exception:
                    pause_task = None

            try:
                await session_done
            finally:
                if pause_task:
                    pause_task.cancel()
                    try:
                        await pause_task
                    except BaseException as exc:
                        if not _is_expected_shutdown_error(exc):
                            pass
                try:
                    if browser.is_connected():
                        await context.close()
                except Exception as exc:
                    if not _is_expected_shutdown_error(exc):
                        pass
                try:
                    if browser.is_connected():
                        await browser.close()
                except Exception as exc:
                    if not _is_expected_shutdown_error(exc):
                        pass
    finally:
        # Keep the custom exception handler installed until asyncio.run tears
        # down this short-lived loop. Playwright Inspector may finalize internal
        # protocol tasks after this coroutine returns.
        await asyncio.sleep(0)

    payload = {
        'base_url': base_url,
        'storage_state': storage_state or '',
        'captured_events': captured,
        'event_count': len(captured),
    }
    session_path.write_bytes(orjson.dumps(payload, option=orjson.OPT_INDENT_2))
    return session_path


def load_guided_capture_session(session_path: Path) -> dict[str, Any]:
    if not session_path.exists():
        return {'captured_events': [], 'event_count': 0}
    return orjson.loads(session_path.read_bytes())
