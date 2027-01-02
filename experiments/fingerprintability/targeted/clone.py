"""Capture only the known local fixture using the deployed upstream cloner."""
import asyncio
import hashlib
import json
from pathlib import Path

from snare.cloner import Cloner
from snare.utils.logger import Logger


async def clone():
    root = Path("/fixture/snare")
    (root / "pages").mkdir(parents=True, exist_ok=True)
    Logger.create_clone_logger(str(root / "clone.log"), None)
    cloner = Cloner("http://reference-fixture:8000", 1, None, str(root))
    await cloner.get_root_host()
    await cloner.run()
    folder = Path(cloner.target_path)
    metadata = json.loads((folder / "meta.json").read_text())
    print(json.dumps({key: {**value, "body_sha256": hashlib.sha256(
        (folder / value["hash"]).read_bytes()).hexdigest()} for key, value in metadata.items()}))


asyncio.run(clone())
