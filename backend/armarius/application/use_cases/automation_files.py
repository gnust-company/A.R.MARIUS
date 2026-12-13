"""Files an automation run hands back (spec 006 T021, FR-015, R6).

Only a run of a **Basic** automation may hand back files (a Workflow's Agent block hands back text
alone, FR-016), and only while it is still running. A run takes at most ten files of at most
25 MiB each. Sending the same bytes under the same name twice records them once: a daemon whose
reply was lost sends again, and must not end up with two copies.

Files are kept in the same store as artifacts, under `automations/<workspace>/<run>/`, and are
read back through the run's own view rights (FR-060a).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import mimetypes
from dataclasses import dataclass
from uuid import UUID

from armarius.application.ports.artifact_store import ArtifactStore
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.automation import AutomationKind, RunFile
from armarius.shared.clock import utcnow
from armarius.shared.errors import BadRequest, Conflict, NotFound, PayloadTooLarge

#: Largest file one run may hand back (FR-015).
MAX_FILE_BYTES = 25 * 1024 * 1024
#: Most files one run may hand back (FR-015).
MAX_FILES = 10
#: Longest file name (data-model).
MAX_NAME = 200


class FileRejected(BadRequest):
    """What was sent cannot be made into a file — 422."""


@dataclass(frozen=True)
class Published:
    file: RunFile
    created: bool


def decode(content: str | None, content_b64: str | None, content_sha256: str | None) -> bytes:
    """The bytes the agent sent, checked against the hash it sent with them, if any."""
    if content_b64 is not None:
        try:
            data = base64.b64decode(content_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise FileRejected("file_content_required") from exc
    elif content is not None:
        data = content.encode("utf-8")
    else:
        raise FileRejected("file_content_required")
    if content_sha256 and hashlib.sha256(data).hexdigest() != content_sha256.strip().lower():
        raise FileRejected("checksum_mismatch")
    return data


def _clean_name(raw: str) -> str:
    name = (raw or "").strip()
    if not name or len(name) > MAX_NAME or "/" in name or "\\" in name or name in (".", ".."):
        raise FileRejected("file_name_invalid", max_length=MAX_NAME)
    return name


class AutomationFileService:
    def __init__(self, uow_factory: UowFactory, store: ArtifactStore) -> None:
        self._uow = uow_factory
        self._store = store

    async def publish(
        self, agent_run_id: UUID, *, name: str, data: bytes
    ) -> Published:
        """Hand back one file for the automation run `agent_run_id` carries out."""
        name = _clean_name(name)
        if len(data) > MAX_FILE_BYTES:
            raise PayloadTooLarge(
                "file_too_large", max_bytes=MAX_FILE_BYTES, byte_size=len(data)
            )
        digest = hashlib.sha256(data).hexdigest()
        async with self._uow() as uow:
            agent_run = await uow.runs.get(agent_run_id)
            ar = (
                await uow.automation_runs.get(agent_run.automation_run_id)
                if agent_run is not None and agent_run.automation_run_id is not None
                else None
            )
            automation = await uow.automations.get(ar.automation_id) if ar else None
            if ar is None or automation is None or automation.kind is not AutomationKind.BASIC:
                raise NotFound("run_not_found")
            if not ar.status.is_open:
                raise Conflict("automation_run_closed")
            held = list(await uow.automation_run_files.list_by_run(ar.id))
        for existing in held:
            if existing.name == name and existing.content_hash == digest:
                return Published(existing, created=False)
        if len(held) >= MAX_FILES:
            raise Conflict("too_many_files", max_files=MAX_FILES)

        stored = await self._store.save_bytes_at(
            f"automations/{ar.workspace_id}/{ar.id}", name, data
        )
        file = RunFile(
            automation_run_id=ar.id,
            workspace_id=ar.workspace_id,
            name=name,
            content_hash=digest,
            byte_size=len(data),
            media_type=mimetypes.guess_type(name)[0] or "application/octet-stream",
            storage_key=stored.uri,
            created_at=utcnow(),
        )
        async with self._uow() as uow:
            await uow.automation_run_files.add(file)
            await uow.commit()
        return Published(file, created=True)

    async def list_for(self, automation_run_id: UUID) -> list[RunFile]:
        """A run's files. The caller has already checked the person may see the run."""
        async with self._uow() as uow:
            return list(await uow.automation_run_files.list_by_run(automation_run_id))

    async def content(
        self,
        automation_run_id: UUID,
        file_id: UUID,
        *,
        may_view: bool,
    ) -> tuple[RunFile, bytes]:
        """One file's bytes, for someone the caller found may see the run (FR-060a)."""
        if not may_view:
            raise NotFound("automation_run_file_not_found")
        async with self._uow() as uow:
            file = await uow.automation_run_files.get(file_id)
        if file is None or file.automation_run_id != automation_run_id:
            raise NotFound("automation_run_file_not_found")
        return file, await self._store.read_bytes(file.storage_key)

