"""Free stock photos and videos for scenes — Pexels and Pixabay (Phase 8 step D4, ADR-0020, ADR-0035).

- ``GET /stock/providers``: the two free providers (off until the owner adds a key and switches one
  on), what their licences allow, and the paid slots (not configured: nothing can be bought).
- ``GET /stock/search``: the owner's search, cached 24 h. Previews come through
  ``GET /stock/preview`` so the browser never contacts the provider.
- ``POST /projects/{id}/scenes/{scene_id}/stock``: the owner picks **one** item for one scene. A job
  reads the item again from the provider's API, downloads that one file, records its rights
  (licence, photographer, link) and draws the scene from it. Agents can never call these endpoints.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from tubeforge import stock
from tubeforge.api.deps import Db, Principal, require
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.v1.projects import QueuedOut, _audit
from tubeforge.api.v1.storyboards import MediaTemplate, _editable
from tubeforge.db.models import ProviderRegistry, Scene
from tubeforge.gateway import registry
from tubeforge.queue import defer_in_transaction
from tubeforge.research.net import FetchBlockedError

router = APIRouter(tags=["stock"])
Search = Annotated[Principal, Depends(require("stock.search"))]
Import = Annotated[Principal, Depends(require("stock.import"))]
ProviderName = Literal["pexels", "pixabay", "unsplash", "wikimedia", "nasa", "openverse"]
STOCK_ERRORS: dict[int | str, dict[str, Any]] = {
    409: problem_doc("STOCK_OFF / STOCK_KEY / NOT_EDITABLE"),
    429: problem_doc("RATE_LIMITED: the provider's free limit"),
    502: problem_doc("STOCK_UNAVAILABLE / STOCK_BLOCKED"),
}


class TermsOut(BaseModel):
    licence_name: str
    licence_url: str
    api_terms_url: str
    summary: str
    not_allowed: list[str]
    credit_line: str
    credit_url: str


class StockProviderOut(BaseModel):
    name: ProviderName
    label: str
    enabled: bool
    has_key: bool
    needs_key: bool = Field(description="False: free without a key (switch it on and use it).")
    key_url: str = Field(description="Where you get the free key ('' when none is needed).")
    kinds: list[Literal["photo", "video"]] = Field(description="What it has: photos, videos or both.")
    terms: TermsOut


class PaidSlotOut(BaseModel):
    code: str
    label: str
    configured: bool = Field(description="Always false: no paid stock adapter exists, nothing can be bought.")


class StockProvidersOut(BaseModel):
    free: list[StockProviderOut]
    paid: list[PaidSlotOut]


class StockItemOut(BaseModel):
    provider: ProviderName
    kind: Literal["photo", "video"]
    id: str
    page_url: str
    author: str
    author_url: str | None
    preview_url: str = Field(description="Served by TubeForge (the browser never contacts the provider).")
    width: int
    height: int
    description: str
    duration_s: float | None
    credit: str


class StockSearchOut(BaseModel):
    provider: ProviderName
    kind: Literal["photo", "video"]
    query: str
    page: int
    total: int
    cached: bool = Field(description="Answered from the 24-hour cache (no request to the provider).")
    items: list[StockItemOut]
    credit_line: str
    credit_url: str


class StockPickIn(BaseModel):
    provider: ProviderName
    kind: Literal["photo", "video"]
    item_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
    template_id: MediaTemplate
    caption: str = Field(default="", max_length=80)
    confirm: bool = Field(description="You chose this one item and accept its licence.")


def _problem(exc: stock.StockError | FetchBlockedError) -> ProblemError:
    if isinstance(exc, FetchBlockedError):
        return ProblemError(502, "STOCK_BLOCKED", "Blocked", str(exc))
    return ProblemError(exc.status, exc.code, "Stock provider", exc.message)


def _terms(p: stock.Provider) -> TermsOut:
    t = p.terms
    return TermsOut(
        licence_name=t.licence_name, licence_url=t.licence_url, api_terms_url=t.api_terms_url,
        summary=t.summary, not_allowed=list(t.not_allowed), credit_line=t.credit_line,
        credit_url=t.credit_url,
    )  # fmt: skip


@router.get("/stock/providers", response_model=StockProvidersOut)
def stock_providers(db: Db, _: Search) -> StockProvidersOut:
    free = [_provider_out(db, p) for p in stock.PROVIDERS.values()]
    paid = [PaidSlotOut(code=c, label=label, configured=False) for c, label in stock.PAID_SLOTS.items()]
    return StockProvidersOut(free=free, paid=paid)


def _preview_link(provider: str, url: str) -> str:
    from urllib.parse import urlencode

    return "/api/v1/stock/preview?" + urlencode({"provider": provider, "u": url}) if url else ""


@router.get("/stock/search", response_model=StockSearchOut, responses=STOCK_ERRORS)
def stock_search(
    request: Request,
    db: Db,
    _: Search,
    provider: ProviderName,
    q: Annotated[str, Query(min_length=2, max_length=100, pattern=r"^[^\x00-\x1f]+$")],
    kind: Literal["photo", "video"] = "photo",
    page: Annotated[int, Query(ge=1, le=20)] = 1,
) -> StockSearchOut:
    """Search one provider (your own free key). Results are cached for 24 hours."""
    p = stock.provider_for(provider)
    try:
        key = stock.ready_key(db, request.app.state.secret_box, p)
        with stock.StockHttp(p.hosts) as http:
            result, cached = stock.search(db, http, p, key, kind, q, page)
    except (stock.StockError, FetchBlockedError) as exc:
        db.commit()  # keep the request count
        raise _problem(exc) from exc
    db.commit()
    items = []
    for raw in result["items"]:
        item = stock.StockItem(**raw)
        items.append(
            StockItemOut(
                provider=provider, kind=kind, id=item.id, page_url=item.page_url, author=item.author,
                author_url=item.author_url, preview_url=_preview_link(provider, item.preview_url),
                width=item.width, height=item.height, description=item.description,
                duration_s=item.duration_s, credit=item.credit(),
            )
        )  # fmt: skip
    return StockSearchOut(
        provider=provider, kind=kind, query=" ".join(q.split()), page=page, total=result["total"],
        cached=cached, items=items, credit_line=p.terms.credit_line, credit_url=p.terms.credit_url,
    )  # fmt: skip


@router.get(
    "/stock/preview",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}, **STOCK_ERRORS},
)
def stock_preview(
    db: Db,
    _: Search,
    provider: ProviderName,
    u: Annotated[str, Query(max_length=1000, pattern=r"^https://")],
) -> Response:
    """A search preview picture from the provider's own image host (never any other address)."""
    p = stock.provider_for(provider)
    row = db.get(ProviderRegistry, p.code)
    if row is None or not row.enabled:
        raise ProblemError(409, "STOCK_OFF", "Stock provider", f"{p.label} is off.")
    try:
        with stock.StockHttp(p.hosts) as http:
            media, body = stock.preview(http, p, u)
    except (stock.StockError, FetchBlockedError) as exc:
        raise _problem(exc) from exc
    return Response(body, media_type=media, headers={"Cache-Control": "private, max-age=86400"})


@router.post(
    "/projects/{project_id}/scenes/{scene_id}/stock",
    response_model=QueuedOut,
    status_code=202,
    responses={**STOCK_ERRORS, 422: problem_doc("SCENE_INVALID")},
)
def pick_stock(
    project_id: uuid.UUID, scene_id: uuid.UUID, body: StockPickIn, request: Request, db: Db, p: Import
) -> Any:
    """Use one stock photo or video you picked for a scene. A job downloads that one file, records its
    licence and credit, and draws the scene from it."""
    if not body.confirm:
        raise ProblemError(
            422, "SCENE_INVALID", "Confirm the licence", "Tick the box to confirm you chose this item."
        )
    provider = stock.provider_for(body.provider)
    if body.kind not in provider.kinds:
        raise ProblemError(422, "STOCK_QUERY", "Stock provider", f"{provider.label} has no {body.kind}s.")
    try:
        stock.ready_key(db, request.app.state.secret_box, provider)
    except stock.StockError as exc:
        raise _problem(exc) from exc
    project, board = _editable(db, project_id, pictures=True)
    scene = db.get(Scene, scene_id)
    if scene is None or scene.storyboard_id != board.id:
        raise not_found("No such scene in the latest storyboard.")
    job = defer_in_transaction(
        db, "media.stock_import", queue="heavy",
        args={"scene_id": str(scene.id), "provider": body.provider, "kind": body.kind,
              "item_id": body.item_id, "template_id": body.template_id, "caption": body.caption,
              "user_id": str(p.user.id)},
    )  # fmt: skip
    _audit(
        request, db, p, "scene.stock_picked", project, scene=scene.position, provider=body.provider,
        kind=body.kind, item_id=body.item_id,
    )  # fmt: skip
    db.commit()
    return QueuedOut(job_id=job)


# ------------------------------------------------------------------ connect a provider in one step
Manage = Annotated[Principal, Depends(require("providers.manage"))]


class ConnectIn(BaseModel):
    secret: str | None = Field(
        default=None, min_length=8, max_length=400, pattern=r"^[\x21-\x7e]+$",
        description="Write-only. Not needed for Wikimedia Commons, NASA and Openverse.",
    )  # fmt: skip


class ConnectOut(BaseModel):
    provider: StockProviderOut
    working: bool = Field(description="A test search with the key worked.")
    message: str


@router.post("/stock/{provider}/connect", response_model=ConnectOut, responses=STOCK_ERRORS)
def connect_stock(provider: ProviderName, body: ConnectIn, request: Request, db: Db, p: Manage) -> ConnectOut:
    """Save your free key, switch the provider on and test it with one search (owner request
    2026-11-29: the free sites "did not open" — this shows plainly whether the key works)."""
    from tubeforge.audit import record, security_event

    prov = stock.provider_for(provider)
    box = request.app.state.secret_box
    if prov.needs_key:
        if not body.secret:
            raise ProblemError(422, "STOCK_KEY", "Key needed", f"Paste your free {prov.label} API key.")
        registry.set_family_key(db, box, registry.family(prov.code), body.secret)
    row = db.get_one(ProviderRegistry, prov.code)
    row.enabled = True
    record(
        db, actor=p.actor, action="provider.key_set" if prov.needs_key else "provider.updated",
        entity_type="provider", entity_id=prov.code, details={"via": "stock connect", "enabled": True},
    )  # fmt: skip
    if prov.needs_key:
        security_event(db, "PROVIDER_KEY_SET", "INFO", user_id=p.user.id, details={"family": prov.name})
    db.commit()
    try:
        with stock.StockHttp(prov.hosts) as http:
            kind: stock.Kind = "photo" if "photo" in prov.kinds else "video"
            found, _ = stock.search(db, http, prov, body.secret or "", kind, "nature", 1)
        working, message = True, f"{prov.label} works: a test search found {found['total']} {kind}s."
    except stock.StockError as exc:
        working, message = False, exc.message
    except FetchBlockedError as exc:
        working, message = False, f"{prov.label} could not be reached from this PC: {exc}"
    db.commit()
    return ConnectOut(provider=_provider_out(db, prov), working=working, message=message)


def _provider_out(db: Session, p: stock.Provider) -> StockProviderOut:
    row = db.get(ProviderRegistry, p.code)
    return StockProviderOut(
        name=p.name, label=p.label, enabled=bool(row and row.enabled), has_key=registry.has_key(db, p.code),
        needs_key=p.needs_key, key_url=p.key_url, kinds=list(p.kinds), terms=_terms(p),
    )  # fmt: skip


@router.post(
    "/projects/{project_id}/stock-fill",
    response_model=QueuedOut,
    status_code=202,
    responses=STOCK_ERRORS,
)
def stock_fill(project_id: uuid.UUID, request: Request, db: Db, p: Import) -> Any:
    """Stock first for this project (ADR-0036): every scene that shows a drawn picture gets a free stock
    video, else a high-quality photo. Charts with research numbers and your own media stay."""
    from tubeforge_agents.stock_media import ready_providers

    if not ready_providers(db, request.app.state.secret_box):
        raise ProblemError(
            409, "STOCK_OFF", "Stock provider",
            "Connect Pexels or Pixabay first (your free key), then try again.",
        )  # fmt: skip
    project, _board = _editable(db, project_id, pictures=True)
    job = defer_in_transaction(db, "media.stock_fill", queue="heavy", args={"project_id": str(project.id)})
    _audit(request, db, p, "scene.stock_fill", project)
    db.commit()
    return QueuedOut(job_id=job)
