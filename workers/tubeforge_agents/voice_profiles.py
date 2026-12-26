"""The owner's own voice profile and clone (ADR-0019, Phase 8 step D). Owner only, live recordings only.

1. **Samples.** The owner asks for a recording token (single use, 10 minutes) and reads the shown
   passage into the Voiceover Studio's live recorder. There is no file upload: audio downloaded from
   anywhere else cannot become a voice profile. Every sample is encrypted (SecretBox, bound to the
   profile) and stored without a rights record, so it can never be served or rendered.
2. **Consent.** After ≥ 3 minutes of samples the owner reads a consent sentence with a random
   8-digit one-time code, live. The job ``voice.verify`` checks the code with local speech-to-text and
   that the consent and the samples are the same speaker (embedding similarity ≥ threshold,
   default 0.75). The result is an append-only ``voice_consents`` row; the profile becomes READY
   or REJECTED. The voice embedding is kept encrypted on the profile.
3. **Clone narration.** A READY profile can narrate: a TubeForge voice speaks the scene, then the
   OpenVoice V2 converter gives it the owner's tone colour, locally. Takes are labelled
   ``voice_source = owner_clone`` in their rights lineage.
4. **Delete** wipes the samples, the consent audio, the embedding and every clone take.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media import audio
from tubeforge_media.tts import clone

from tubeforge.assets import add_sensitive, blob_path
from tubeforge.audit import Actor
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    MediaAsset,
    NarrationSegment,
    RecordingToken,
    User,
    VoiceConsent,
    VoiceProfile,
)
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.secrets import SecretBox

SYSTEM = Actor("SYSTEM", "voice-verifier")
TOKEN_TTL = timedelta(minutes=10)
SAMPLE_PURPOSE = "voice-profile-audio"
EMBEDDING_PURPOSE = "voice-profile-embedding"
MAX_SAMPLE_S = 120.0

#: Passages to read for samples: varied sounds and sentence shapes, the owner's own words.
PROMPTS = (
    "The morning light crept over the hills, and one by one the birds began to sing. Somewhere below, a "
    "river carried last night's rain towards the sea,"
    " patient and unhurried, as it has for thousands of years.",
    "Have you ever wondered why a cup of tea tastes better on a cold day? Part of it is warmth, part of it "
    "is habit, and part of it, believe it or not, is the sound of the kettle itself.",
    "Numbers can surprise us. Twelve, fifty-eight, three hundred and four. Say them slowly: each one "
    "carries a rhythm, and a good narrator lets that rhythm breathe.",
    "In the quiet of the forest, a fox pauses. It listens, turns its head, and then, without a sound, it "
    "is gone. What did it hear? We may never know, but we can guess.",
    "Thank you for watching. If you learned something today, take a moment to share it with someone "
    "who would enjoy it as much as you did.",
)


class VoiceError(ValueError):
    """The step cannot be done (the message is shown to the owner)."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _owner(profile: VoiceProfile) -> Actor:
    return Actor("OWNER", str(profile.owner_user_id))


def create_profile(db: Session, owner: User, label: str) -> VoiceProfile:
    profile = VoiceProfile(
        id=uuid7(), owner_user_id=owner.id, label=label.strip()[:40] or "My voice",
        state="RECORDING_SAMPLES", engine="OPENVOICE_V2", sample_asset_ids=[],
    )  # fmt: skip
    db.add(profile)
    db.flush()
    return profile


def owned(db: Session, profile_id: uuid.UUID, owner_id: uuid.UUID) -> VoiceProfile:
    profile = db.get(VoiceProfile, profile_id)
    if profile is None or profile.owner_user_id != owner_id or profile.state == "DELETED":
        raise VoiceError("No such voice profile.")
    return profile


def issue_token(
    db: Session, profile: VoiceProfile, purpose: str, owner_name: str, now: datetime
) -> tuple[str, RecordingToken]:
    """A single-use recording token; for consent also the sentence to read with a one-time code."""
    if purpose == "SAMPLE":
        if profile.state != "RECORDING_SAMPLES":
            raise VoiceError("Samples are recorded before the consent step.")
        prompt = PROMPTS[len(profile.sample_asset_ids or []) % len(PROMPTS)]
        code = None
    else:
        if profile.state != "CONSENT_PENDING":
            raise VoiceError("Record your samples first, then the consent.")
        code = "".join(secrets.choice("0123456789") for _ in range(8))
        spoken = " ".join(code)
        prompt = (
            f"I am {owner_name}. This is my own voice, recorded live, and I agree that TubeForge may use it "
            f"to narrate my own videos. My code is {spoken}."
        )
    token = secrets.token_urlsafe(32)
    row = RecordingToken(
        id=uuid7(), voice_profile_id=profile.id, purpose=purpose, token_sha256=_hash(token),
        prompt_text=prompt, one_time_code=code, expires_at=now + TOKEN_TTL,
    )  # fmt: skip
    db.add(row)
    db.flush()
    return token, row


def use_token(db: Session, profile: VoiceProfile, purpose: str, token: str, now: datetime) -> RecordingToken:
    row = db.scalar(select(RecordingToken).where(RecordingToken.token_sha256 == _hash(token or "")))
    if row is None or row.voice_profile_id != profile.id or row.purpose != purpose:
        raise VoiceError("This recording was not started in the Voiceover Studio. Press Record again.")
    if row.used_at is not None:
        raise VoiceError("This recording was already saved. Press Record again for a new one.")
    if row.expires_at < now:
        raise VoiceError("The recording took longer than 10 minutes. Press Record again.")
    row.used_at = now
    return row


def _seal(box: SecretBox, profile: VoiceProfile, data: bytes) -> bytes:
    sealed = box.seal(data, purpose=SAMPLE_PURPOSE, associated=profile.id.bytes)
    return sealed.key_id.encode() + b"\n" + sealed.ciphertext


def _unseal(box: SecretBox, profile: VoiceProfile, blob: bytes) -> bytes:
    key_id, _, ciphertext = blob.partition(b"\n")
    return box.open(ciphertext, key_id=key_id.decode(), purpose=SAMPLE_PURPOSE, associated=profile.id.bytes)


def add_sample(
    db: Session, box: SecretBox, data_dir: Path, profile: VoiceProfile, wav: bytes, token: str, now: datetime
) -> MediaAsset:
    row = use_token(db, profile, "SAMPLE", token, now)
    pcm = audio.clean(audio.read_wav(wav))
    if pcm.seconds > MAX_SAMPLE_S:
        raise VoiceError("Keep each sample under 2 minutes.")
    asset = add_sensitive(
        db, data_dir, _seal(box, profile, audio.to_wav(pcm)), kind="VOICE_SAMPLE",
        created_by=("USER", str(profile.owner_user_id)), duration_s=pcm.seconds,
    )  # fmt: skip
    row.asset_id = asset.id
    profile.sample_asset_ids = [*(profile.sample_asset_ids or []), asset.id]
    profile.sample_seconds = Decimal(str(round(float(profile.sample_seconds or 0) + pcm.seconds, 2)))
    db.flush()
    return asset


def samples_done(db: Session, profile: VoiceProfile, now: datetime) -> None:
    engine.transition(
        db,
        MACHINES["voice_profile"],
        profile.id,
        "samples_done",
        actor=_owner(profile),
        now=now,
    )


def add_consent(
    db: Session, box: SecretBox, data_dir: Path, profile: VoiceProfile, wav: bytes, token: str, now: datetime
) -> tuple[MediaAsset, RecordingToken]:
    """The live consent recording; the profile moves to VERIFYING (the job ``voice.verify`` checks it)."""
    row = use_token(db, profile, "CONSENT", token, now)
    pcm = audio.clean(audio.read_wav(wav))
    asset = add_sensitive(
        db, data_dir, _seal(box, profile, audio.to_wav(pcm)), kind="VOICE_SAMPLE",
        created_by=("USER", str(profile.owner_user_id)), duration_s=pcm.seconds,
    )  # fmt: skip
    row.asset_id = asset.id
    engine.transition(
        db, MACHINES["voice_profile"], profile.id, "consent_recorded", actor=_owner(profile),
        payload={"consent_audio_asset_id": str(asset.id), "one_time_code": row.one_time_code,
                 "consent_token_id": str(row.id)}, now=now,
    )  # fmt: skip
    return asset, row


def verify(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    profile_id: uuid.UUID,
    consent_asset_id: uuid.UUID,
    token_id: uuid.UUID,
    *,
    threshold: float = 0.75,
    language: str = "en",
    now: datetime,
) -> VoiceConsent:
    """Check the consent (code + same speaker), record it, and make the profile READY or REJECTED."""
    profile = db.get_one(VoiceProfile, profile_id, populate_existing=True)
    if profile.state != "VERIFYING":
        raise VoiceError(f"The profile is {profile.state}, not VERIFYING.")
    row = db.get_one(RecordingToken, token_id)

    def plain(asset_id: uuid.UUID) -> bytes:
        asset = db.get_one(MediaAsset, asset_id)
        return _unseal(box, profile, blob_path(data_dir, asset.sha256, asset.mime_type).read_bytes())

    consent_wav = plain(consent_asset_id)
    samples = [plain(a) for a in profile.sample_asset_ids or []]
    transcript = clone.transcribe(data_dir, consent_wav, language)
    matched = clone.code_matches(transcript, row.one_time_code or "")
    voice = clone.embed(data_dir, samples)
    score = clone.similarity(voice, clone.embed(data_dir, [consent_wav]))
    accepted = matched and score >= threshold
    consent = VoiceConsent(
        id=uuid7(), voice_profile_id=profile.id, consent_text=row.prompt_text,
        one_time_code=row.one_time_code or "",
        recording_asset_id=consent_asset_id, stt_transcript=transcript[:2000], code_matched=matched,
        speaker_similarity=Decimal(str(round(max(min(score, 9.999), -9.999), 3))),
        threshold=Decimal(str(threshold)), result="ACCEPTED" if accepted else "REJECTED",
    )  # fmt: skip
    db.add(consent)
    if accepted:
        sealed = box.seal(voice.to_bytes(), purpose=EMBEDDING_PURPOSE, associated=profile.id.bytes)
        profile.embedding_enc, profile.key_id = sealed.ciphertext, sealed.key_id
    db.flush()
    event = "verified" if accepted else "verification_failed"
    facts = {"stt_code_match": matched, "speaker_similarity": score}
    engine.transition(db, MACHINES["voice_profile"], profile.id, event, actor=SYSTEM, payload=facts, now=now)
    return consent


def check_failed(db: Session, profile_id: uuid.UUID, reason: str, now: datetime) -> bool:
    """The consent check could not run (tools missing, an error): back to consent, with the reason."""
    profile = db.get_one(VoiceProfile, profile_id, populate_existing=True)
    if profile.state != "VERIFYING":
        return False
    engine.transition(
        db, MACHINES["voice_profile"], profile.id, "check_failed", actor=SYSTEM,
        payload={"reason": reason[:300]}, now=now,
    )  # fmt: skip
    return True


def record_consent_again(db: Session, profile: VoiceProfile, now: datetime) -> None:
    engine.transition(
        db, MACHINES["voice_profile"], profile.id, "record_consent_again", actor=_owner(profile), now=now
    )


def consent_asset_ids(db: Session, profile: VoiceProfile) -> list[uuid.UUID]:
    """Consent recordings, newest first (also the ones whose check did not run)."""
    rows = db.scalars(
        select(RecordingToken.asset_id)
        .join(MediaAsset, MediaAsset.id == RecordingToken.asset_id)
        .where(RecordingToken.voice_profile_id == profile.id, RecordingToken.purpose == "CONSENT")
        .where(MediaAsset.deleted_at.is_(None))
        .order_by(RecordingToken.used_at.desc())
    )
    return [a for a in rows if a is not None]


def recording_wav(
    db: Session, box: SecretBox, data_dir: Path, profile: VoiceProfile, asset_id: uuid.UUID
) -> bytes:
    """One of the owner's own recordings, decrypted for listening (owner request 2026-12-26)."""
    allowed = {*(profile.sample_asset_ids or []), *consent_asset_ids(db, profile)}
    if profile.preview_asset_id is not None:
        allowed.add(profile.preview_asset_id)
    asset = db.get(MediaAsset, asset_id)
    if asset_id not in allowed or asset is None or asset.deleted_at is not None:
        raise VoiceError("That recording is not part of your voice profile.")
    return _unseal(box, profile, blob_path(data_dir, asset.sha256, asset.mime_type).read_bytes())


def remove_sample(
    db: Session, data_dir: Path, profile: VoiceProfile, asset_id: uuid.UUID, now: datetime
) -> None:
    """Remove one sample while recording (a take you did not like)."""
    if profile.state != "RECORDING_SAMPLES":
        raise VoiceError("Samples can be removed only while you are still recording them.")
    ids = list(profile.sample_asset_ids or [])
    if asset_id not in ids:
        raise VoiceError("That sample is not part of your voice profile.")
    asset = db.get_one(MediaAsset, asset_id)
    blob_path(data_dir, asset.sha256, asset.mime_type).unlink(missing_ok=True)
    asset.deleted_at = now
    ids.remove(asset_id)
    profile.sample_asset_ids = ids
    left = float(profile.sample_seconds or 0) - float(asset.duration_s or 0)
    profile.sample_seconds = Decimal(str(round(max(left, 0.0), 2)))
    db.flush()


PREVIEW_TEXT = (
    "Hello! This is my own voice, made by TubeForge on my computer. "
    "I am checking how it sounds before it narrates my videos."
)


def make_preview(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    profile_id: uuid.UUID,
    voice_id: str,
    text: str,
    now: datetime,
) -> MediaAsset:
    """ "Hear my cloned voice": a TubeForge voice speaks a sentence, the clone turns it into the owner's
    voice. Kept encrypted on the profile (no rights record, so it can never go into a video)."""
    from tubeforge_media.tts import engines, registry

    profile = db.get_one(VoiceProfile, profile_id, populate_existing=True)
    target = embedding_of(box, profile)
    voice = registry.get(voice_id)
    if voice is None:
        raise VoiceError("Choose one of the listed voices to start from.")
    if not clone.installed(data_dir):
        raise VoiceError("The voice-clone tools are not installed: run tubeforge.ps1 install-voice-clone.")
    try:
        take = engines.speak(data_dir, voice, (text or PREVIEW_TEXT)[:300], 1.0)
        pcm = audio.clean(audio.read_wav(clone.convert(data_dir, take, target)))
    except (engines.TtsError, audio.AudioError) as exc:
        raise VoiceError(str(exc)) from exc
    asset = add_sensitive(
        db, data_dir, _seal(box, profile, audio.to_wav(pcm)), kind="VOICE_SAMPLE",
        created_by=("SYSTEM", "voice-preview"), duration_s=pcm.seconds,
    )  # fmt: skip
    old = db.get(MediaAsset, profile.preview_asset_id) if profile.preview_asset_id else None
    if old is not None and old.deleted_at is None:
        blob_path(data_dir, old.sha256, old.mime_type).unlink(missing_ok=True)
        old.deleted_at = now
    profile.preview_asset_id = asset.id
    db.flush()
    return asset


def embedding_of(box: SecretBox, profile: VoiceProfile) -> clone.Embedding:
    if profile.state != "READY" or profile.embedding_enc is None or profile.key_id is None:
        raise VoiceError("Your voice profile is not ready.")
    data = box.open(
        profile.embedding_enc, key_id=profile.key_id, purpose=EMBEDDING_PURPOSE, associated=profile.id.bytes
    )
    return clone.Embedding.from_bytes(data)


def delete_profile(db: Session, data_dir: Path, profile: VoiceProfile, now: datetime) -> int:
    """Delete the profile: samples, consent audio, embedding and every clone take. Returns files removed."""
    engine.transition(
        db,
        MACHINES["voice_profile"],
        profile.id,
        "delete",
        actor=_owner(profile),
        now=now,
    )
    removed = 0
    consent_ids = list(
        db.scalars(select(VoiceConsent.recording_asset_id).where(VoiceConsent.voice_profile_id == profile.id))
    )
    consent_ids += [a for a in consent_asset_ids(db, profile) if a not in consent_ids]
    if profile.preview_asset_id is not None:
        consent_ids.append(profile.preview_asset_id)
    for asset_id in [*(profile.sample_asset_ids or []), *consent_ids]:
        asset = db.get(MediaAsset, asset_id)
        if asset is not None and asset.deleted_at is None:
            blob_path(data_dir, asset.sha256, asset.mime_type).unlink(missing_ok=True)
            asset.deleted_at = now
            removed += 1
    clone_assets = list(db.scalars(
        select(MediaAsset).join(AssetRights, AssetRights.asset_id == MediaAsset.id)
        .where(AssetRights.lineage["voice_profile_id"].astext == str(profile.id))
    ))  # fmt: skip
    for asset in clone_assets:
        blob_path(data_dir, asset.sha256, asset.mime_type).unlink(missing_ok=True)
        asset.deleted_at = now
        removed += 1
    for take in db.scalars(
        select(NarrationSegment).where(NarrationSegment.audio_asset_id.in_([a.id for a in clone_assets]))
    ):
        db.delete(take)
    profile.embedding_enc, profile.key_id, profile.sample_asset_ids = None, None, []
    profile.preview_asset_id = None
    profile.deleted_at = now
    db.flush()
    return removed
