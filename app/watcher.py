"""Phase 6 : surveillance du dossier d'upload (watchdog) -> ingestion automatique."""
from __future__ import annotations

import logging
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from app.config import UPLOAD_DIR

log = logging.getLogger(__name__)


def wait_until_stable(path: Path, timeout: float = 30.0, interval: float = 0.5) -> bool:
    """Attend que la copie du fichier soit terminée (taille stable)."""
    last, deadline = -1, time.time() + timeout
    while time.time() < deadline:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return False
        if size == last and size > 0:
            return True
        last = size
        time.sleep(interval)
    return False


class PdfHandler(FileSystemEventHandler):
    def __init__(self, on_ingested=None):
        self.on_ingested = on_ingested
        self._seen: dict[str, float] = {}

    def _handle(self, raw_path: str):
        path = Path(raw_path)
        if path.suffix.lower() != ".pdf" or time.time() - self._seen.get(raw_path, 0) < 2:
            return
        self._seen[raw_path] = time.time()
        if not wait_until_stable(path):
            log.warning("Fichier instable ou disparu : %s", path)
            return
        try:
            from app.ingestion import ingest_pdf  # import différé (évite de charger la BDD au test)
            res = ingest_pdf(path)
            log.info("Watchdog : %s -> %s (%s)", path.name, res.status, res.message)
            if res.status == "ingested" and self.on_ingested:
                self.on_ingested(res)
        except Exception:  # ne jamais tuer le watcher
            log.exception("Échec d'ingestion de %s", path)

    def on_created(self, event):
        if not event.is_directory:
            self._handle(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            self._handle(event.dest_path)


def watch(folder: Path = UPLOAD_DIR, on_ingested=None, block: bool = True) -> Observer:
    folder.mkdir(parents=True, exist_ok=True)
    for pdf in sorted(folder.glob("*.pdf")):  # rattrapage des fichiers déposés hors-ligne
        PdfHandler(on_ingested)._handle(str(pdf))
    obs = Observer()
    obs.schedule(PdfHandler(on_ingested), str(folder), recursive=False)
    obs.start()
    log.info("Surveillance de %s", folder)
    if block:
        try:
            while obs.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            obs.stop()
        obs.join()
    return obs
