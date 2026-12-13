"""Free stock photos and videos in scenes (Phase 8 step D4, ADR-0035; stock first: ADR-0036).

Two ways in:

- **The owner picks one item** for a scene (:func:`import_for_scene`).
- **Stock first** (owner request 2026-11-29: "add the video first, then images … luxury images"):
  when Pexels or Pixabay is switched on with the owner's key, :func:`fill_scenes` gives every scene a
  free stock **video** first, else a high-quality **photo**, else it keeps TubeForge's drawn picture.
  Charts with research numbers stay charts (their numbers must come from the brief). Each item is
  used once per video. A scene that gets nothing keeps its drawn picture, with the reason.

**Shots (gap G7, owner request 2026-12-13).** A long scene needs more than one picture:
:func:`fill_shots` adds extra free stock clips and photos to each scene, about one per 5 s of its
speech (2.2 s in a Short), searched with the words of the sentences each one will play under, then
with the scene's own search words. They are kept in ``template_params["shots"]`` and A16 shows them
in turn. Charts and the owner's own media are left alone.

Every item is read again from the provider's API by its id (the download address never comes from a
browser), that one file is downloaded, checked like the owner's own files (type, size, safe
decoding), stored with its rights record (licence, credit, source page, item id), and the scene is
drawn from it with the channel's brand.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from sqlalchemy.orm import Session

from tubeforge import progress, stock
from tubeforge.assets import Rights, add_asset
from tubeforge.db.models import MediaAsset, Scene, Storyboard, VideoProject
from tubeforge.research.net import FetchBlockedError
from tubeforge.secrets import SecretBox
from tubeforge_agents.storyboard import PICTURE_EDIT_STATES, SceneEditError, attach_media

TERMS_CHECKED = "2026-11-29"
STOCK_TEMPLATE = "ken_burns_photo"  # full picture; the renderer adds the motion (Phase 9)
#: Templates whose content must stay drawn: their numbers come from the research brief.
KEEP_DRAWN = {"bar_chart", "line_chart", "pie_chart", "number_counter"}
STOP = set(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "with",
        "from",
        "by",
        "is",
        "are",
        "was",
        "were",
        "be",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "as",
        "into",
        "over",
        "under",
        "about",
        "your",
        "you",
        "we",
        "our",
        "their",
        "his",
        "her",
        "show",
        "shows",
        "showing",
        "scene",
        "shot",
        "close",
        "up",
        "text",
        "screen",
        "on-screen",
        "title",
        "because",
        "when",
        "what",
        "which",
        "while",
        "then",
        "than",
        "they",
        "them",
        "there",
        "here",
        "have",
        "has",
        "had",
        "can",
        "could",
        "will",
        "would",
        "should",
        "just",
        "more",
        "most",
        "very",
        "also",
        "even",
        "only",
        "much",
        "many",
        "some",
        "every",
        "each",
        "after",
        "before",
        "during",
        "not",
        "no",
        "do",
        "does",
        "did",
        "been",
        "being",
        "how",
        "why",
        "who",
        "if",
        "so",
        "but",
        "all",
        "one",
        "two",
        "get",
        "gets",
        "make",
        "makes",
        "like",
        "really",
        "actually",
        "something",
        "thing",
        "things",
        "people",
        "time",
        "way",
        "you're",
        "it's",
        "that's",
        "don't",
    ]
)
#: Seconds of a scene per shot (long-form, Short); kept in step with A16 (``assembly.SHOT_S``).
SHOT_AIM_S = {"LONG": 5.0, "SHORT": 2.2}
SCENE_PADDING_S = 0.8  # transition, lead and tail around a scene's speech
MAX_EXTRA = 12  # extra pictures per scene at most
SHOTS_CHOSEN_BY = "TubeForge (more pictures for long scenes, owner request 2026-12-13)"


def _check_project(db: Session, scene: Scene) -> VideoProject:
    project = db.get_one(VideoProject, db.get_one(Storyboard, scene.storyboard_id).project_id)
    if project.state not in PICTURE_EDIT_STATES:
        raise SceneEditError(f"Scenes cannot be changed while the project is {project.state}.")
    return project


def store_item(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    scene: Scene,
    provider: stock.Provider,
    http: stock.StockHttp,
    item: stock.StockItem,
    *,
    chosen_by: str,
    created_by: tuple[str, str],
    key: str = "",
) -> tuple[MediaAsset, bytes | None]:
    """Download one item and store it with its rights. Returns the asset and, for a video, the
    provider's thumbnail picture (used as the keyframe when ffmpeg is not installed yet)."""
    from tubeforge_media import scene_media

    mime, data = stock.download(http, item, key)
    sniffed = scene_media.sniff(data)
    allowed = scene_media.IMAGE_TYPES if item.kind == "photo" else {"video/mp4", "video/webm"}
    if sniffed not in allowed:
        raise SceneEditError(f"{provider.label} sent a file that is not a usable {item.kind}.")
    thumbnail: bytes | None = None
    if item.kind == "photo":
        scene_media.decode_image(data)  # safe decoding before anything stores it
    elif item.preview_url:
        try:
            thumbnail = stock.preview(http, provider, item.preview_url)[1]
        except (stock.StockError, FetchBlockedError):
            thumbnail = None
    terms = provider.terms
    asset = add_asset(
        db, data_dir, data, mime_type=sniffed, kind="IMAGE" if item.kind == "photo" else "VIDEO_CLIP",
        origin="STOCK_FREE_API",
        rights=Rights(
            basis="STOCK_FREE_LICENCE", licence_name=item.licence or terms.licence_name,
            licence_url=item.licence_url or terms.licence_url, commercial_use_allowed=True,
            attribution_required=item.credit_required, attribution_text=item.credit(),
            source_provider=provider.label, source_url=item.page_url or None, source_asset_id=item.id,
            lineage={"use": "scene media", "scene_id": str(scene.id), "provider": provider.code,
                     "author": item.author, "author_url": item.author_url, "chosen_by": chosen_by,
                     "api_terms": terms.api_terms_url, "terms_checked": TERMS_CHECKED,
                     "fetched_at": datetime.now(UTC).isoformat(), "content_type": mime},
        ),
        created_by=created_by, channel_id=project.channel_id, project_id=project.id,
        width=item.download_width or item.width or None, height=item.height or None,
        duration_s=item.duration_s,
    )  # fmt: skip
    return asset, thumbnail


def import_for_scene(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    scene_id: uuid.UUID,
    provider_name: str,
    kind: str,
    item_id: str,
    template_id: str,
    caption: str = "",
    *,
    user_id: str,
    http: stock.StockHttp | None = None,
) -> Scene:
    """The ONE item the owner picked for a scene (job ``media.stock_import``)."""
    if kind not in ("photo", "video"):
        raise SceneEditError("Choose a photo or a video.")
    scene = db.get_one(Scene, scene_id)
    project = _check_project(db, scene)
    provider = stock.provider_for(provider_name)
    key = stock.ready_key(db, box, provider)
    client = http or stock.StockHttp(provider.hosts)
    try:
        progress.report(10, f"Asking {provider.label} for the {kind} you picked")
        item = stock.item(db, client, provider, key, cast(stock.Kind, kind), item_id)
        progress.report(30, f"Downloading the {kind} from {provider.label}")
        asset, thumbnail = store_item(
            db, data_dir, project, scene, provider, client, item,
            chosen_by=user_id, created_by=("USER", user_id), key=key,
        )  # fmt: skip
    finally:
        if http is None:
            client.close()
    progress.report(60, f"Drawing scene {scene.position}")
    return attach_media(
        db, data_dir, scene.id, asset.id, template_id, caption, treatment="STOCK_MEDIA",
        thumbnail=thumbnail, why=f"you picked this {kind} on {provider.label}",
    )  # fmt: skip


# ------------------------------------------------------------------------------------ stock first
def ready_providers(db: Session, box: SecretBox) -> list[tuple[stock.Provider, str]]:
    """The free stock providers switched on with a key, Pexels first."""
    out = []
    for provider in stock.PROVIDERS.values():
        try:
            out.append((provider, stock.ready_key(db, box, provider)))
        except stock.StockError:
            continue
    return out


def search_terms(scene: Scene) -> list[str]:
    """The visual plan's stock search phrases, else the main words of the visual idea."""
    terms = [str(t) for t in (scene.template_params or {}).get("_stock_search_terms", []) if str(t).strip()]
    if terms:
        return terms[:3]
    words = [
        w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", scene.visual_instruction or "") if w.lower() not in STOP
    ]
    return [" ".join(words[:4])] if len(words) >= 1 else []


def keywords(text: str, limit: int = 3) -> str:
    """The first few meaningful words of a sentence, as a stock search."""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", text) if w.lower() not in STOP and len(w) > 2]
    return " ".join(words[:limit])


def extra_needed(scene: Scene, fmt: str) -> int:
    """How many extra pictures a scene needs so it changes about every 5 s (2.2 s in a Short)."""
    seconds = float(scene.duration_s or 0) + SCENE_PADDING_S
    return max(0, min(MAX_EXTRA, round(seconds / SHOT_AIM_S.get(fmt, 5.0)) - 1))


def beat_terms(scene: Scene, fmt: str) -> list[str]:
    """For each extra picture, search words from the sentences it plays under."""
    from tubeforge_agents.storyboard import _split

    need = extra_needed(scene, fmt)
    sents = _split(scene.narration or "")
    if need == 0:
        return []
    out = []
    for k in range(1, need + 1):  # extra k covers the (k+1)-th of need+1 equal parts of the scene
        a, b = (
            len(sents) * k // (need + 1),
            max(len(sents) * (k + 1) // (need + 1), len(sents) * k // (need + 1) + 1),
        )
        out.append(keywords(" ".join(sents[a:b])))
    return out


@dataclass
class FillResult:
    videos: int = 0
    photos: int = 0
    kept: int = 0
    notes: dict[int, str] = field(default_factory=dict)  # scene position → why it kept its drawing
    shots: int = 0  # extra pictures and clips added to long scenes (gap G7)


def fill_scenes(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    project: VideoProject,
    scenes: list[Scene],
    *,
    only_drawn: bool = True,
    http_for: Callable[[stock.Provider], stock.StockHttp] | None = None,
) -> FillResult:
    """Stock first: a free stock video for each scene, else a high-quality photo, else keep the drawing.

    ``only_drawn`` leaves scenes alone that already show the owner's own or picked media.
    ``http_for`` (tests) maps a provider to its HTTP client."""
    result = FillResult()
    providers = ready_providers(db, box)
    if not providers:
        return result
    look = stock.Look(orientation="portrait" if project.format == "SHORT" else "landscape", quality=True)
    used: set[tuple[str, str]] = {
        (str(s.template_params.get("_stock_provider")), str(s.template_params.get("_stock_id")))
        for s in scenes
        if s.template_params and s.template_params.get("_stock_id")
    } | {
        (str(shot.get("provider")), str(shot.get("id")))
        for s in scenes
        for shot in (s.template_params or {}).get("shots") or []
        if isinstance(shot, dict) and shot.get("id")
    }
    clients: dict[str, stock.StockHttp] = {}

    def client(p: stock.Provider) -> stock.StockHttp:
        if p.name not in clients:
            clients[p.name] = http_for(p) if http_for else stock.StockHttp(p.hosts)
        return clients[p.name]

    try:
        for i, scene in enumerate(scenes):
            progress.report(
                40 + 50 * i // max(len(scenes), 1), f"Finding stock for scene {i + 1} of {len(scenes)}"
            )
            if scene.template_id in KEEP_DRAWN:
                result.kept += 1
                result.notes[scene.position] = "a chart with numbers from your research stays drawn"
                continue
            if only_drawn and scene.treatment in ("OWNER_MEDIA", "STOCK_MEDIA"):
                continue
            terms = search_terms(scene)
            if not terms:
                result.kept += 1
                result.notes[scene.position] = "no search words for this scene"
                continue
            done, why = _fill_one(db, data_dir, project, scene, providers, client, terms, look, used)
            if done == "video":
                result.videos += 1
            elif done == "photo":
                result.photos += 1
            else:
                result.kept += 1
                result.notes[scene.position] = why
        for i, scene in enumerate(scenes):
            progress.report(
                90 + 9 * i // max(len(scenes), 1), f"More pictures for long scenes ({i + 1} of {len(scenes)})"
            )
            if scene.template_id in KEEP_DRAWN or scene.treatment == "OWNER_MEDIA":
                continue
            result.shots += fill_shots(db, data_dir, project, scene, providers, client, look, used)
    finally:
        for c in clients.values():
            c.close()
    db.flush()
    return result


def _fill_one(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    scene: Scene,
    providers: list[tuple[stock.Provider, str]],
    client: Callable[[stock.Provider], stock.StockHttp],
    terms: list[str],
    look: stock.Look,
    used: set[tuple[str, str]],
) -> tuple[str | None, str]:
    from tubeforge_media.scene_media import MediaError

    why = "no stock video or photo matched the scene"
    kinds: tuple[stock.Kind, ...] = ("video", "photo")
    for kind in kinds:
        for provider, key in providers:
            if kind not in provider.kinds:
                continue
            http = client(provider)
            for term in terms:
                try:
                    found, _cached = stock.search(db, http, provider, key, kind, term, 1, look)
                    pick = next((x for x in found["items"] if (provider.name, x["id"]) not in used), None)
                    if pick is None:
                        continue
                    item = stock.item(db, http, provider, key, kind, pick["id"])
                    if not item.download_url:
                        continue
                    with db.begin_nested():
                        asset, thumbnail = store_item(
                            db, data_dir, project, scene, provider, http, item,
                            chosen_by="TubeForge (stock first, owner setting 2026-11-29)",
                            created_by=("SYSTEM", "tubeforge_agents.stock_media"), key=key,
                        )  # fmt: skip
                        attach_media(
                            db, data_dir, scene.id, asset.id, STOCK_TEMPLATE,
                            (scene.on_screen_text or "")[:80], treatment="STOCK_MEDIA", thumbnail=thumbnail,
                            why=f"stock {kind} from {provider.label} (search: {term})",
                        )  # fmt: skip
                        params = dict(scene.template_params or {})
                        params.update(_stock_provider=provider.name, _stock_id=item.id)
                        scene.template_params = params
                    used.add((provider.name, item.id))
                    return kind, ""
                except stock.StockError as exc:
                    why = exc.message
                    if exc.code in ("RATE_LIMITED", "STOCK_KEY"):
                        break  # this provider cannot help now; try the next one
                except (FetchBlockedError, SceneEditError, MediaError) as exc:
                    why = str(exc)
    return None, why


def fill_shots(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    scene: Scene,
    providers: list[tuple[stock.Provider, str]],
    client: Callable[[stock.Provider], stock.StockHttp],
    look: stock.Look,
    used: set[tuple[str, str]],
) -> int:
    """Add the extra stock pictures and clips a long scene still needs (gap G7). Returns how many."""
    from tubeforge_media.scene_media import MediaError

    params = dict(scene.template_params or {})
    shots = list(params.get("shots") or [])
    terms = beat_terms(scene, project.format)
    added = 0
    blocked: set[str] = set()  # providers that cannot help now (rate limit, key)
    for k in range(len(shots), len(terms)):
        tries = [t for t in [terms[k], *search_terms(scene)] if t]
        kinds: tuple[stock.Kind, ...] = ("video", "photo") if k % 2 == 0 else ("photo", "video")
        found = False
        for kind in kinds:
            for provider, key in providers:
                if found or kind not in provider.kinds or provider.name in blocked:
                    continue
                http = client(provider)
                for term in tries:
                    try:
                        page, _cached = stock.search(db, http, provider, key, kind, term, 1, look)
                        pick = next((x for x in page["items"] if (provider.name, x["id"]) not in used), None)
                        if pick is None:
                            continue
                        item = stock.item(db, http, provider, key, kind, pick["id"])
                        if not item.download_url:
                            continue
                        with db.begin_nested():
                            asset, _thumb = store_item(
                                db, data_dir, project, scene, provider, http, item,
                                chosen_by=SHOTS_CHOSEN_BY,
                                created_by=("SYSTEM", "tubeforge_agents.stock_media"), key=key,
                            )  # fmt: skip
                        used.add((provider.name, item.id))
                        shots.append(
                            {"asset_id": str(asset.id), "kind": kind, "provider": provider.name,
                             "id": item.id, "search": term}
                        )  # fmt: skip
                        added += 1
                        found = True
                        break
                    except stock.StockError as exc:
                        if exc.code in ("RATE_LIMITED", "STOCK_KEY"):
                            blocked.add(provider.name)
                            break
                    except (FetchBlockedError, SceneEditError, MediaError):
                        continue
        if not found:
            break  # nothing more to find now; A16 frames the scene's own picture anew instead
    if added:
        params["shots"] = shots
        scene.template_params = params
    return added


def fill_more_shots(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    project: VideoProject,
    scenes: list[Scene],
    *,
    http_for: Callable[[stock.Provider], stock.StockHttp] | None = None,
) -> int:
    """Only the extra pictures for long scenes (the Video Studio's *More pictures*), gap G7."""
    providers = ready_providers(db, box)
    if not providers:
        return 0
    look = stock.Look(orientation="portrait" if project.format == "SHORT" else "landscape", quality=True)
    used: set[tuple[str, str]] = {
        (str(p.get("_stock_provider")), str(p.get("_stock_id")))
        for s in scenes
        if (p := s.template_params or {}).get("_stock_id")
    } | {
        (str(shot.get("provider")), str(shot.get("id")))
        for s in scenes
        for shot in (s.template_params or {}).get("shots") or []
        if isinstance(shot, dict) and shot.get("id")
    }
    clients: dict[str, stock.StockHttp] = {}

    def client(p: stock.Provider) -> stock.StockHttp:
        if p.name not in clients:
            clients[p.name] = http_for(p) if http_for else stock.StockHttp(p.hosts)
        return clients[p.name]

    added = 0
    try:
        for i, scene in enumerate(scenes):
            progress.report(
                10 + 70 * i // max(len(scenes), 1), f"Pictures for scene {i + 1} of {len(scenes)}"
            )
            if scene.template_id in KEEP_DRAWN or scene.treatment == "OWNER_MEDIA":
                continue
            added += fill_shots(db, data_dir, project, scene, providers, client, look, used)
    finally:
        for c in clients.values():
            c.close()
    db.flush()
    return added
