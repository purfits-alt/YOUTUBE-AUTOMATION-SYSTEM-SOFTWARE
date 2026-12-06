"""External editors registry (ADR-0021, Phase 9 step E), every one off until the owner enables it.

Licence notes as found 2026-11-08 (ADR-0021) and re-read 2026-12-06: CapCut's built-in music and
effects are not cleared for monetised YouTube on the free plan; Canva's Popular Music cannot be used
in monetised content by free users; Filmora's free version adds a watermark. ``watermark_on_free_plan``
is only set where it is known (Filmora: yes; open-source apps: no); unknown stays NULL.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN = "Open source and free; no watermark."
# code, name, kind, video, thumbnail, launch, url, licence notes, watermark on the free plan
ROWS: list[tuple[str, str, str, bool, bool, str, str | None, str, bool | None]] = [
    ("canva", "Canva", "WEB", True, True, "URL", "https://www.canva.com/",
     "Canva's Popular Music cannot be used in monetised videos on the free plan. Pro items need an "
     "active Pro plan (a design with free and Pro items follows the Pro licence).", None),
    ("capcut", "CapCut", "DESKTOP", True, True, "EXE", "https://www.capcut.com/",
     "CapCut's built-in music and effects are not cleared for monetised YouTube on the free plan and "
     "can cause Content ID claims. Use your own or TubeForge's music instead.", None),
    ("inshot", "InShot", "MOBILE", True, True, "MANUAL", None,
     "Phone app: copy the files to your phone, edit there, then copy the export back into the "
     "return folder.", None),
    ("filmora", "Filmora", "DESKTOP", True, True, "EXE", None,
     "The free version adds a watermark to every export; removing it needs a paid plan.", True),
    ("davinci", "DaVinci Resolve", "DESKTOP", True, False, "EXE", None,
     "The free version is enough for YouTube videos.", False),
    ("kdenlive", "Kdenlive", "DESKTOP", True, False, "EXE", None, OPEN, False),
    ("shotcut", "Shotcut", "DESKTOP", True, False, "EXE", None, OPEN, False),
    ("openshot", "OpenShot", "DESKTOP", True, False, "EXE", None, OPEN, False),
    ("gimp", "GIMP", "DESKTOP", False, True, "EXE", None, OPEN, False),
    ("krita", "Krita", "DESKTOP", False, True, "EXE", None, OPEN, False),
    ("photopea", "Photopea", "WEB", False, True, "URL", "https://www.photopea.com/",
     "Web app, free with ads.", None),
    ("adobe_express", "Adobe Express", "WEB", False, True, "URL", "https://new.express.adobe.com/",
     "Premium templates and stock need a paid plan.", None),
    ("premiere", "Premiere Pro", "DESKTOP", True, False, "EXE", None,
     "Your own Adobe subscription; TubeForge never pays for it.", False),
    ("photoshop", "Photoshop", "DESKTOP", False, True, "EXE", None,
     "Your own Adobe subscription; TubeForge never pays for it.", False),
]  # fmt: skip


def upgrade() -> None:
    for code, name, kind, video, thumb, launch, url, notes, watermark in ROWS:
        op.execute(
            sa.text(
                "INSERT INTO external_editors (code, name, kind, supports_video, supports_thumbnail,"
                " launch_type, url, enabled, licence_notes, watermark_on_free_plan)"
                " VALUES (:code, :name, :kind, :video, :thumb, :launch, :url, false, :notes, :watermark)"
                " ON CONFLICT (code) DO NOTHING"
            ).bindparams(
                code=code,
                name=name,
                kind=kind,
                video=video,
                thumb=thumb,
                launch=launch,
                url=url,
                notes=notes,
                watermark=watermark,
            )
        )


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM external_editors WHERE code = ANY(:codes) AND code NOT IN"
                " (SELECT editor_code FROM external_edit_sessions)").bindparams(codes=[r[0] for r in ROWS])
    )  # fmt: skip
