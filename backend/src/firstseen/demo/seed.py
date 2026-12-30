"""Seeds the bundled fictional demo files on boot, so a judge can click straight in."""

from __future__ import annotations

import logging
from pathlib import Path

from firstseen.api.service import Service, split_upload
from firstseen.core.models import ClosingFile

DATA = Path(__file__).parent / "data" / "files"
log = logging.getLogger(__name__)


async def seed_demo(service: Service) -> int:
    if not DATA.exists():
        return 0
    seeded = 0
    for folder in sorted(p for p in DATA.iterdir() if p.is_dir()):
        file = ClosingFile.model_validate_json((folder / "file.json").read_text())
        if service.store.get_file(file.file_id) is not None:
            continue
        service.create_file(file, demo=True)
        raws = split_upload("thread.mbox", (folder / "thread.mbox").read_bytes())
        service.add_raw(file.file_id, raws)
        await service.analyse_now(file.file_id)
        seeded += 1
        log.info("demo file seeded", extra={"file_id": file.file_id})
    return seeded
