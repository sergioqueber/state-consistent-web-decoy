"""Clone the one lab nginx host using the unmodified upstream cloner."""
import asyncio
import json
import shutil
from pathlib import Path

from snare.cloner import Cloner
from snare.utils.logger import Logger

root = Path("/fixture/snare")
if root.exists():
    shutil.rmtree(root)
(root / "pages").mkdir(parents=True)
Logger.create_clone_logger(str(root / "clone.log"), None)


async def clone():
    cloner = Cloner("http://nginx-control", 0, None, str(root))
    await cloner.get_root_host()
    await cloner.run()
    folder = Path(cloner.target_path)
    meta = json.loads((folder / "meta.json").read_text())
    error = (folder / meta["/status_404"]["hash"]).read_text()
    if "<hr/>" not in error or "nginx" not in error:
        raise RuntimeError("The clone does not contain a reserialized stock nginx error page")
    print(json.dumps({"metadata": meta, "cloned_404": error}))


asyncio.run(clone())
