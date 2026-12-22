"""A small shop API to practise on. Run: python scripts/sample_site.py [--port 8765] [--v2]

Everything here is made up. `--v2` changes the API so Change Intelligence has something to find.
"""

import argparse
import asyncio

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

DEMO_TOKEN = "demo-token-not-a-secret"

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Sample Shop</title></head>
<body>
<h1>Sample Shop</h1>
<button id="load">Load products</button> <button id="next">Next page</button>
<button id="buy">Add to cart</button>
<input id="search" placeholder="Search products">
<pre id="out">Loading…</pre>
<script>
let page = 1;
const out = document.getElementById("out");
const headers = { Authorization: "Bearer __TOKEN__" };
async function call(url, options) {
  const res = await fetch(url, options);
  const text = await res.text();
  out.textContent = res.status + " " + text;
  return text;
}
async function load() {
  await call("/api/products?page=" + page + "&limit=3");
  await call("/api/products/1");
  await call("/api/products/2");
  await call("/api/me", { headers });
}
document.getElementById("load").onclick = load;
document.getElementById("next").onclick = () => { page += 1; load(); };
document.getElementById("buy").onclick = () => call("/api/cart", {
  method: "POST", headers: { ...headers, "Content-Type": "application/json" },
  body: JSON.stringify({ product_id: 1, quantity: 2 }) });
document.getElementById("search").onchange = (e) => call("/api/search?q=" + encodeURIComponent(e.target.value));
load().then(() => __EXTRA__);
try {
  const socket = new WebSocket("ws://" + location.host + "/ws/prices");
  socket.onopen = () => socket.send("subscribe");
} catch (error) { console.warn(error); }
</script></body></html>"""


def create_app(v2: bool = False) -> FastAPI:
    app = FastAPI(title="Sample Shop")

    def product(ident: int) -> dict:
        base = {"id": ident, "name": f"Product {ident}", "in_stock": ident % 2 == 0, "tags": ["demo"]}
        if v2:  # price became a string, `tags` was removed, `currency` is new
            base.pop("tags")
            return {**base, "price": f"{ident * 9.5:.2f}", "currency": "EUR"}
        return {**base, "price": ident * 9.5}

    def require(authorization: str) -> None:
        if authorization != f"Bearer {DEMO_TOKEN}":
            raise HTTPException(401, "Missing or wrong token")

    @app.get("/", response_class=HTMLResponse)
    def index():
        extra = 'call("/api/categories")' if v2 else "null"
        return PAGE.replace("__TOKEN__", DEMO_TOKEN).replace("__EXTRA__", extra)

    @app.get("/api/products")
    def products(response: Response, page: int = 1, limit: int = 3):
        response.headers["X-RateLimit-Limit"] = "100"
        response.headers["X-RateLimit-Remaining"] = "99"
        start = (page - 1) * limit
        items = [product(i) for i in range(start + 1, min(start + limit, 9) + 1)]
        return {"items": items, "page": page, "limit": limit, "total": 9, "has_more": start + limit < 9}

    @app.get("/api/products/{ident}")
    def one(ident: int):
        if not 1 <= ident <= 9:
            raise HTTPException(404, "Unknown product")
        return product(ident)

    @app.get("/api/search")
    def search(q: str = ""):
        return {"query": q, "results": [product(i) for i in range(1, 4)]}

    @app.get("/api/me")
    def me(authorization: str = Header("")):
        require(authorization)
        return {"id": 42, "name": "Demo Shopper", "email": "shopper@example.com"}

    @app.post("/api/cart", status_code=201)
    def add(item: dict, authorization: str = Header("")):
        require(authorization)
        return {"cart_id": 7, "lines": [item]}

    @app.delete("/api/cart/{ident}", status_code=204)
    def remove(ident: int, authorization: str = Header("")):
        require(authorization)

    if v2:

        @app.get("/api/categories")
        def categories():
            return [{"id": 1, "title": "Demo"}]

    @app.websocket("/ws/prices")
    async def prices(socket: WebSocket):
        await socket.accept()
        try:
            await socket.receive_text()
            for tick in range(3):
                await socket.send_json({"product_id": 1, "price": 9.5 + tick})
                await asyncio.sleep(0.2)
            await socket.receive_text()
        except WebSocketDisconnect:
            pass

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--v2", action="store_true", help="serve the changed API")
    args = parser.parse_args()
    uvicorn.run(create_app(args.v2), host="127.0.0.1", port=args.port, log_level="warning")
