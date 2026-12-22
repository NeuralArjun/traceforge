"""Visible, user-controlled Chromium sessions with live screencast and traffic capture.

Nothing is hidden: every session streams its screen to the UI, and there is no stealth,
CAPTCHA solving or cookie export. Browser contexts are thrown away when a session ends.
"""

import asyncio
import base64
import logging
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright

from app.core.config import get_settings
from app.database.db import session_scope
from app.models.models import BrowserSession, utcnow
from app.security.netguard import BlockedTarget, is_authorized, parse_target, require_authorized
from app.security.proxy import egress_proxy
from app.security.redact import redact_body, redact_text, redact_url
from app.services.capture import rebuild_inventory, store_exchange

log = logging.getLogger(__name__)
VIEWPORT = {"width": 1280, "height": 800}
ALWAYS_BLOCKED_METHODS = {"PUT", "PATCH", "DELETE"}

SNAPSHOT_JS = """() => {
  const out = [];
  document.querySelectorAll('[data-tf]').forEach(e => e.removeAttribute('data-tf'));
  for (const el of document.querySelectorAll('a,button,input,select,textarea,[role=button],[onclick]')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || el.disabled) continue;
    el.setAttribute('data-tf', out.length);
    out.push({index: out.length, tag: el.tagName.toLowerCase(), type: el.type || '',
      text: (el.innerText || el.getAttribute('aria-label') || el.placeholder || el.name || '').trim().slice(0, 80),
      href: el.getAttribute('href') || ''});
    if (out.length >= 80) break;
  }
  return {title: document.title, url: location.href, elements: out,
          text: document.body ? document.body.innerText.slice(0, 2000) : ''};
}"""


class Session:
    def __init__(self, session_id: int, project_id: int, capture_id: int, domains: list, allow_writes: bool):
        self.id, self.project_id, self.capture_id = session_id, project_id, capture_id
        self.domains, self.allow_writes = domains, allow_writes
        self.context = self.page = self.cdp = None
        self.subscribers: set[asyncio.Queue] = set()
        self.diagnostics: list[dict] = []
        self.history: list[dict] = []
        self.initiators: dict[str, str] = {}
        self.started: dict = {}
        self.sockets: dict = {}
        self.ai_acting = False
        self.count = 0
        self.tasks: set[asyncio.Task] = set()

    def publish(self, message: dict) -> None:
        for queue in list(self.subscribers):
            if queue.full():
                queue.get_nowait()  # drop the oldest frame rather than block the browser
            queue.put_nowait(message)

    def note(self, level: str, text: str) -> None:
        entry = {"level": level, "text": redact_text(text)[:400], "at": datetime.now(timezone.utc).isoformat()}
        self.diagnostics = [*self.diagnostics[-199:], entry]
        self.publish({"type": "diagnostic", **entry})

    def spawn(self, coroutine) -> None:
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


class BrowserManager:
    def __init__(self):
        self.sessions: dict[int, Session] = {}
        self._playwright = None
        self._browser = None
        self._lock = asyncio.Lock()

    async def _ensure_browser(self):
        async with self._lock:
            if self._browser and self._browser.is_connected():
                return self._browser
            proxy = await egress_proxy.start()
            self._playwright = self._playwright or await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=get_settings().browser_headless,
                proxy={"server": proxy, "bypass": "<-loopback>"},  # loopback must go through the proxy too
                args=["--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
            )
            return self._browser

    def get(self, session_id: int) -> Session:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Browser session is not running")
        return session

    async def open(self, session: Session, url: str) -> None:
        if len(self.sessions) >= get_settings().max_browser_sessions:
            raise BlockedTarget("Too many browser sessions; close one first")
        browser = await self._ensure_browser()
        session.context = await browser.new_context(viewport=VIEWPORT, accept_downloads=False, service_workers="block")
        await session.context.route("**/*", lambda route: self._guard(session, route))
        context = session.context
        context.on("request", lambda r: session.started.__setitem__(r, (time.perf_counter(), utcnow().isoformat())))
        context.on("requestfinished", lambda r: session.spawn(self._record(session, r)))
        context.on("requestfailed", lambda r: session.spawn(self._record(session, r, r.failure or "failed")))
        context.on("page", lambda page: session.spawn(self._attach(session, page)))
        self.sessions[session.id] = session
        try:
            page = await context.new_page()  # fires "page", which attaches screencast and listeners
            for _ in range(100):
                if session.page is page and session.cdp:
                    break
                await asyncio.sleep(0.05)
            await self.navigate(session, url)
        except Exception:
            await self.close(session.id)
            raise

    async def _guard(self, session: Session, route) -> None:
        request = route.request
        try:
            url = request.url
            if url.startswith(("data:", "blob:")):
                return await route.continue_()
            target = parse_target(url)
            top_level = request.is_navigation_request() and request.frame.parent_frame is None
            authorized = is_authorized(target.host, target.port, session.domains)
            if top_level and not authorized:
                session.note("warning", f"Blocked navigation to unauthorized domain {target.host}:{target.port}")
                return await route.abort("blockedbyclient")
            blocked = set() if session.allow_writes else set(ALWAYS_BLOCKED_METHODS)
            if session.ai_acting and not session.allow_writes:
                blocked.add("POST")
            if request.method in blocked:
                session.note("warning", f"Blocked {request.method} {redact_url(url)} (write requests are disabled)")
                return await route.abort("blockedbyclient")
            await route.continue_()
        except (BlockedTarget, PlaywrightError) as exc:
            session.note("warning", str(exc))
            try:
                await route.abort("blockedbyclient")
            except PlaywrightError:
                pass

    async def _attach(self, session: Session, page) -> None:
        if session.page is page:
            return
        session.page = page
        page.on("console", lambda m: session.note("error", f"Console: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: session.note("error", f"Page error: {e}"))
        page.on("websocket", lambda ws: self._websocket(session, ws))
        page.on("framenavigated", lambda frame: self._navigated(session, page, frame))
        page.on("dialog", lambda d: session.spawn(d.dismiss()))
        cdp = await session.context.new_cdp_session(page)

        def on_frame(event):
            session.publish({"type": "frame", "data": event["data"]})
            session.spawn(self._ack(cdp, event["sessionId"]))

        def on_will_send(event):
            initiator = event.get("initiator", {})
            stack = (initiator.get("stack") or {}).get("callFrames") or [{}]
            source = initiator.get("url") or stack[0].get("url", "")
            session.initiators[event["request"]["url"]] = f"{initiator.get('type', '')} {redact_url(source) if source else ''}".strip()

        cdp.on("Page.screencastFrame", on_frame)
        cdp.on("Network.requestWillBeSent", on_will_send)
        await cdp.send("Network.enable")
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 800})
        session.cdp = cdp

    async def _ack(self, cdp, frame_id) -> None:
        try:
            await cdp.send("Page.screencastFrameAck", {"sessionId": frame_id})
        except PlaywrightError:
            pass

    def _navigated(self, session: Session, page, frame) -> None:
        if frame != page.main_frame:
            return
        url = redact_url(page.url)
        session.history.append({"url": url, "at": datetime.now(timezone.utc).isoformat()})
        session.publish({"type": "url", "url": url})

    async def _record(self, session: Session, request, failure: str = "") -> None:
        started, started_at = session.started.pop(request, (time.perf_counter(), None))
        try:
            target = parse_target(request.url)
            if not is_authorized(target.host, target.port, session.domains):
                return  # data minimisation: third-party traffic is not stored
            response = None if failure else await request.response()
            body, size, headers, status = None, 0, {}, 0
            if response:
                status = response.status
                headers = await response.all_headers()
                if not 300 <= status < 400:
                    try:
                        raw = await response.body()
                        size = len(raw)
                        body = raw[: get_settings().max_body_bytes * 2].decode("utf-8", errors="replace")
                    except PlaywrightError:
                        pass
            exchange = {
                "method": request.method, "url": request.url, "headers": await request.all_headers(),
                "body": request.post_data, "resource_type": request.resource_type,
                "initiator": session.initiators.get(request.url, ""), "status": status,
                "resp_headers": headers, "resp_body": body, "resp_content_type": headers.get("content-type", ""),
                "size": size, "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "failure": failure, "started_at": started_at,
            }
            with session_scope() as db:
                row = store_exchange(db, session.capture_id, exchange)
                summary = {"id": row.id, "method": row.method, "url": row.url, "status": status}
            session.count += 1
            session.publish({"type": "request", "request": summary, "count": session.count})
        except (BlockedTarget, ValueError):
            return
        except PlaywrightError as exc:
            log.debug("Exchange not recorded: %s", exc)
        except Exception:
            log.exception("Failed to record an exchange")
            session.note("error", "One exchange could not be recorded; see server log")

    def _websocket(self, session: Session, ws) -> None:
        parts = urlsplit(ws.url)
        if not is_authorized((parts.hostname or "").lower(), parts.port or (443 if parts.scheme == "wss" else 80), session.domains):
            return
        frames: list[str] = []
        state = {"request_id": None}

        def save(direction: str, payload) -> None:
            if len(frames) >= 200:
                return
            text = payload if isinstance(payload, str) else f"<{len(payload)} binary bytes>"
            frames.append(f"{direction} {redact_body(text[:4000])}")
            with session_scope() as db:
                from app.models.models import Request

                if state["request_id"] is None:
                    row = store_exchange(db, session.capture_id, {
                        "method": "GET", "url": ws.url, "resource_type": "websocket", "status": 101,
                        "resp_content_type": "text/plain", "resp_body": "",
                    })
                    state["request_id"] = row.id
                row = db.get(Request, state["request_id"])
                if row and row.response:
                    row.response.body = "\n".join(frames)
                    row.response.size = len(row.response.body)
            session.publish({"type": "websocket", "url": redact_url(ws.url), "direction": direction})

        ws.on("framesent", lambda p: save("SENT", p))
        ws.on("framereceived", lambda p: save("RECV", p))

    async def navigate(self, session: Session, url: str) -> None:
        require_authorized(url, session.domains)
        try:
            response = await session.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            if response and response.status >= 400:
                session.note("warning", f"Page responded with HTTP {response.status}")
            await self._check_challenges(session)
        except PlaywrightError as exc:
            session.note("error", f"Navigation failed: {str(exc).splitlines()[0]}")

    async def _check_challenges(self, session: Session) -> None:
        found = await session.page.evaluate(
            """() => !!document.querySelector('iframe[src*="captcha"],.g-recaptcha,.h-captcha,#cf-challenge-running,input[autocomplete="one-time-code"]')"""
        )
        if found:
            session.note("warning", "CAPTCHA or MFA step detected. Complete it yourself in the browser; TraceForge will not bypass it.")

    async def input(self, session: Session, action: dict) -> None:
        page, kind = session.page, action.get("type")
        try:
            if kind == "click":
                await page.mouse.click(float(action["x"]), float(action["y"]))
            elif kind == "text":
                await page.keyboard.type(str(action["text"])[:2000])
            elif kind == "key":
                await page.keyboard.press(str(action["key"])[:30])
            elif kind == "scroll":
                await page.mouse.wheel(float(action.get("dx", 0)), float(action.get("dy", 0)))
            elif kind == "navigate":
                await self.navigate(session, urljoin(page.url, action["url"]))
            elif kind == "back":
                await page.go_back(wait_until="domcontentloaded")
            elif kind == "forward":
                await page.go_forward(wait_until="domcontentloaded")
            elif kind == "reload":
                await page.reload(wait_until="domcontentloaded")
        except PlaywrightError as exc:
            session.note("error", str(exc).splitlines()[0])

    async def screenshot(self, session: Session) -> str:
        return base64.b64encode(await session.page.screenshot(type="jpeg", quality=70)).decode()

    async def snapshot(self, session: Session) -> dict:
        return await session.page.evaluate(SNAPSHOT_JS)

    async def perform(self, session: Session, proposal: dict) -> None:
        """Run one AI-proposed step that the user approved."""
        kind = proposal.get("action")
        session.ai_acting = True
        try:
            if kind == "navigate":
                await self.navigate(session, urljoin(session.page.url, str(proposal.get("url", ""))))
            elif kind in ("click", "type"):
                element = session.page.locator(f'[data-tf="{int(proposal["index"])}"]')
                if kind == "click":
                    await element.click(timeout=5000)
                elif await element.get_attribute("type") == "password":
                    raise BlockedTarget("The assistant never types into password fields; do that yourself")
                else:
                    await element.fill(str(proposal.get("text", ""))[:500], timeout=5000)
            await asyncio.sleep(1.0)
        except PlaywrightError as exc:
            session.note("error", f"Step failed: {str(exc).splitlines()[0]}")
        finally:
            session.ai_acting = False

    async def close(self, session_id: int) -> None:
        session = self.sessions.pop(session_id, None)
        if session is None:
            return
        if session.tasks:
            await asyncio.wait(session.tasks, timeout=5)
        if session.context:
            try:
                await session.context.close()
            except PlaywrightError:
                pass
        with session_scope() as db:
            record = db.get(BrowserSession, session_id)
            if record:
                record.status, record.closed_at = "closed", utcnow()
            rebuild_inventory(db, session.project_id)
        session.publish({"type": "closed"})

    async def shutdown(self) -> None:
        for session_id in list(self.sessions):
            await self.close(session_id)
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = self._playwright = None
        await egress_proxy.stop()


browser_manager = BrowserManager()
