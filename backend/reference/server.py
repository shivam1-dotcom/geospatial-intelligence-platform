"""Same-origin assets with a tight policy for the no-build API explorer."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

ROOT = Path(__file__).parent
FILES = {
    "reference.css": "text/css",
    "reference.js": "text/javascript",
    "mark.svg": "image/svg+xml",
}
POLICY = (
    "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; "
    "script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:"
)


def register(app: FastAPI) -> None:
    @app.get("/docs", include_in_schema=False)
    def reference() -> FileResponse:
        return FileResponse(
            ROOT / "reference.html",
            media_type="text/html",
            headers={"Content-Security-Policy": POLICY, "Cache-Control": "no-store"},
        )

    @app.get("/docs/{asset}", include_in_schema=False)
    def asset_file(asset: str) -> FileResponse:
        if asset not in FILES:
            raise HTTPException(404, "Reference asset not found")
        return FileResponse(
            ROOT / asset, media_type=FILES[asset], headers={"Cache-Control": "no-cache"}
        )

    @app.get("/redoc", include_in_schema=False)
    def alternative() -> RedirectResponse:
        return RedirectResponse("/docs")
