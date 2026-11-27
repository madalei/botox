"""
Rapports d'analyse écrits par les backtests (tests/backtests/reports/<exchange>/), lus par le frontend (page Analyses).
- *.json : rapports structurés (walk-forward), avec tableaux et courbes
- *.txt  : sortie texte de chaque backtest (conftest.py), affichée telle quelle
"""
import json
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app.config import applicationSettings

router = APIRouter()


def _reports_dir() -> Path:
    return Path(applicationSettings.reports_dir).resolve()


def _summary(path: Path, root: Path) -> dict:
    report_id = path.relative_to(root).as_posix()
    summary = {
        "id": report_id,
        "kind": "text",
        "exchange": path.parent.name if path.parent != root else "",
        "name": path.stem,
        "title": path.stem,
        "created_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
    }
    if path.suffix == ".json":
        try:
            content = json.loads(path.read_text())
            summary.update(kind=content.get("kind", "json"), title=content.get("title", path.stem),
                           created_at=content.get("created_at", summary["created_at"]))
        except (json.JSONDecodeError, OSError):
            summary["kind"] = "invalid"
    return summary


@router.get("/reports")
def list_reports():
    """Rapports disponibles, du plus récent au plus ancien. Liste vide si le dossier n'existe pas (ex. serveur)."""
    root = _reports_dir()
    if not root.is_dir():
        return []
    paths = [p for p in root.rglob("*") if p.is_file() and p.suffix in (".json", ".txt")]
    return sorted((_summary(p, root) for p in paths), key=lambda s: s["created_at"], reverse=True)


@router.get("/reports/{report_id:path}")
def get_report(report_id: str):
    """Contenu d'un rapport : le JSON tel quel, ou {"kind": "text", "content": ...} pour un .txt."""
    root = _reports_dir()
    path = (root / report_id).resolve()
    # Refuse tout chemin qui sortirait du dossier des rapports (ex. "../../.env")
    if root not in path.parents or path.suffix not in (".json", ".txt") or not path.is_file():
        raise HTTPException(status_code=404, detail=f"Report not found: {report_id}")
    if path.suffix == ".json":
        try:
            return {"id": report_id, **json.loads(path.read_text())}
        except json.JSONDecodeError:
            raise HTTPException(status_code=422, detail=f"Invalid JSON report: {report_id}")
    return {"id": report_id, "kind": "text", "title": path.stem, "content": path.read_text()}
