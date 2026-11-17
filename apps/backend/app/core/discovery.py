"""Tool discovery: scan the tools directory and load every valid manifest.

Design notes worth keeping:
  * Loading is parallelised with asyncio.to_thread — 40 tools must not serialise
    startup.
  * One broken tool is skipped with a log, never fatal (unless strict mode).
  * Optional Ed25519 manifest signature + router hash = tamper detection, which
    is how you let other teams ship tools without trusting them implicitly.
"""

import asyncio
import hashlib
import json
from pathlib import Path

from app.config import settings
from app.core.manifest import ToolManifest
from app.core.registry import TOOLS_DIR
from app.infrastructure.logging import get_logger

logger = get_logger(__name__)


def _verify_signature(tool_dir: Path, manifest_bytes: bytes) -> bool:
    """Verify manifest.json.sig (Ed25519) when a public key is configured."""
    if not settings.TOOL_SIGNING_PUBLIC_KEY:
        return True  # signing not configured -> skip (fine for local-demo)
    sig_path = tool_dir / "manifest.json.sig"
    if not sig_path.exists():
        logger.error("manifest signature missing", extra={"tool_dir": str(tool_dir)})
        return False
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(settings.TOOL_SIGNING_PUBLIC_KEY))
        key.verify(sig_path.read_bytes(), manifest_bytes)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("manifest signature invalid", extra={"error": str(exc)})
        return False


def _load_one(tool_dir: Path) -> ToolManifest | None:
    manifest_path = tool_dir / "manifest.json"
    router_path = tool_dir / "router.py"
    if not manifest_path.exists() or not router_path.exists():
        return None

    raw = manifest_path.read_bytes()

    # Tamper check: router.py hash declared in the manifest must match on disk.
    declared_hash = ""
    try:
        declared_hash = json.loads(raw).get("routerHash", "")
    except json.JSONDecodeError:
        logger.error("manifest is not valid JSON", extra={"tool_dir": str(tool_dir)})
        return None
    if declared_hash:
        actual = hashlib.sha256(router_path.read_bytes()).hexdigest()
        if actual != declared_hash:
            logger.error(
                "router hash mismatch — possible tampering",
                extra={"tool_dir": str(tool_dir), "expected": declared_hash, "actual": actual},
            )
            return None

    if not _verify_signature(tool_dir, raw):
        return None

    try:
        return ToolManifest.from_dict(json.loads(raw))
    except Exception as exc:  # noqa: BLE001
        logger.error("invalid manifest", extra={"tool_dir": str(tool_dir), "error": str(exc)})
        return None


async def discover_tools() -> list[ToolManifest]:
    entries = [p for p in TOOLS_DIR.iterdir() if p.is_dir() and not p.name.startswith("_")]
    results = await asyncio.gather(
        *(asyncio.to_thread(_load_one, entry) for entry in entries),
        return_exceptions=True,
    )
    tools: list[ToolManifest] = []
    for result in results:
        if isinstance(result, Exception):
            logger.error("discovery task failed", extra={"error": str(result)})
            continue
        if result is not None:
            tools.append(result)
    logger.info("tool discovery complete", extra={"count": len(tools)})
    return tools
