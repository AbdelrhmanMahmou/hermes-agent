"""The asset store: what he actually gave us, and nothing else.

A video names a logo, a font, a colour, an earlier recording. Each of those is either
something he has already sent or it is not available, and the difference has to be a lookup
rather than a guess. So every asset is copied into one store with its provenance, and a
render asks the store before it draws anything.

The rule this module exists to enforce: **no improvisation**. A missing logo is not redrawn,
a missing font is not swapped for a similar one, and a colour he named is not approximated.
:meth:`AssetStore.require` raises :class:`MissingAsset` and the render stops with a sentence
he can act on.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

KINDS = ("logo", "font", "audio", "video", "image", "other")
_EXTENSIONS = {
    "logo": (".png", ".webp"),
    "font": (".ttf", ".otf", ".ttc"),
    "audio": (".wav", ".mp3", ".m4a", ".ogg", ".flac"),
    "video": (".mp4", ".mov", ".mkv", ".webm"),
    "image": (".png", ".jpg", ".jpeg", ".webp", ".heic"),
}


class MissingAsset(LookupError):
    """An asset he named is not in the store. Carries what he asked for and what exists."""

    def __init__(self, name: str, kind: Optional[str], available: Iterable[str]) -> None:
        self.name = name
        self.kind = kind
        self.available = sorted(available)
        known = "، ".join(self.available[:12]) if self.available else "مفيش أصول محفوظة لسه"
        label = f"{kind} " if kind else ""
        super().__init__(
            f"مفيش {label}بالاسم «{name}» في الأصول المحفوظة. الموجود: {known}. "
            f"ابعت الملف أو قول الاسم الصح، ومش هرسم بديل من عندي.")


@dataclass
class Asset:
    asset_id: str
    kind: str
    name: str
    path: str
    source: str = ""
    aliases: list[str] = field(default_factory=list)
    added_at: float = 0.0
    sha256: str = ""

    def to_dict(self) -> dict:
        return {
            "asset_id": self.asset_id, "kind": self.kind, "name": self.name, "path": self.path,
            "source": self.source, "aliases": list(self.aliases), "added_at": self.added_at,
            "sha256": self.sha256,
        }


def _norm(text: str) -> str:
    """A name as it is compared: case-folded, article-free, punctuation-free."""
    folded = " ".join(str(text or "").casefold().replace("_", " ").replace("-", " ").split())
    for prefix in ("ال", "the "):
        if folded.startswith(prefix) and len(folded) > len(prefix) + 1:
            folded = folded[len(prefix):]
    return "".join(char for char in folded if char.isalnum() or char.isspace()).strip()


def _slug(text: str) -> str:
    return "-".join(_norm(text).split()) or "asset"


def default_root() -> Path:
    """Where the store lives: beside the other per-profile data, not in a temp cache."""
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home()) / "video-assets"


class AssetStore:
    """A directory of files plus an index of what they are and where they came from."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root else default_root()
        self.index_path = self.root / "index.json"

    # ── reading ────────────────────────────────────────────────────────────
    def _load(self) -> list[Asset]:
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items = raw.get("assets") if isinstance(raw, dict) else raw
        out: list[Asset] = []
        for item in items or []:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            out.append(Asset(
                asset_id=str(item.get("asset_id") or ""), kind=str(item.get("kind") or "other"),
                name=str(item.get("name") or ""), path=str(item["path"]),
                source=str(item.get("source") or ""),
                aliases=[str(a) for a in item.get("aliases") or []],
                added_at=float(item.get("added_at") or 0.0), sha256=str(item.get("sha256") or ""),
            ))
        return out

    def _save(self, assets: list[Asset]) -> None:
        from utils.files import atomic_write_text

        self.root.mkdir(parents=True, exist_ok=True)
        payload = {"assets": [asset.to_dict() for asset in assets], "updated_at": time.time()}
        atomic_write_text(self.index_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    def all(self, kind: Optional[str] = None) -> list[Asset]:
        return [asset for asset in self._load() if kind is None or asset.kind == kind]

    def find(self, name: str, kind: Optional[str] = None) -> Optional[Asset]:
        """The asset he means, by name or alias. Exact match first, then a contained word."""
        needle = _norm(name)
        if not needle:
            return None
        candidates = [asset for asset in self.all(kind) if Path(asset.path).exists()]
        for asset in candidates:
            if needle in {_norm(asset.name), *(_norm(alias) for alias in asset.aliases)}:
                return asset
        for asset in candidates:
            haystack = " ".join([_norm(asset.name), *(_norm(alias) for alias in asset.aliases)])
            if needle and needle in haystack:
                return asset
        return None

    def require(self, name: str, kind: Optional[str] = None) -> Asset:
        """The asset, or a refusal that names what does exist. Never a substitute."""
        found = self.find(name, kind)
        if found is not None:
            return found
        available = [asset.name for asset in self.all(kind)]
        raise MissingAsset(name, kind, available)

    # ── writing ────────────────────────────────────────────────────────────
    def add(self, path: Path, *, kind: str, name: str = "", source: str = "",
            aliases: Iterable[str] = ()) -> Asset:
        """Copy a file into the store with its provenance. The copy is the durable one."""
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(str(path))
        if kind not in KINDS:
            raise ValueError(f"unknown asset kind {kind!r}; one of {KINDS}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        existing = [asset for asset in self.all() if asset.sha256 == digest and asset.kind == kind]
        if existing:
            return existing[0]  # the same file twice is one asset
        label = name or path.stem
        target_dir = self.root / kind
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{_slug(label)}-{digest[:8]}{path.suffix.lower()}"
        shutil.copyfile(path, target)
        asset = Asset(
            asset_id=f"{kind}-{digest[:12]}", kind=kind, name=label, path=str(target),
            source=source or str(path), aliases=[str(alias) for alias in aliases],
            added_at=time.time(), sha256=digest,
        )
        assets = self._load()
        assets.append(asset)
        self._save(assets)
        return asset

    def scan(self, directory: Path, *, kind: Optional[str] = None, source: str = "") -> list[Asset]:
        """Index files that are already on disk (a folder he pointed at). Copies, never moves."""
        added: list[Asset] = []
        directory = Path(directory)
        if not directory.is_dir():
            return added
        for path in sorted(directory.iterdir()):
            if not path.is_file():
                continue
            guessed = kind or _kind_for(path)
            if guessed is None:
                continue
            try:
                added.append(self.add(path, kind=guessed, source=source or str(path)))
            except (OSError, ValueError):
                continue
        return added

    def describe(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for asset in self.all():
            out.setdefault(asset.kind, []).append(
                {"name": asset.name, "path": asset.path, "source": asset.source,
                 "exists": Path(asset.path).exists()})
        return out


def _kind_for(path: Path) -> Optional[str]:
    suffix = path.suffix.lower()
    for kind, extensions in _EXTENSIONS.items():
        if suffix in extensions:
            return kind
    return None
