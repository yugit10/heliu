"""Install pinned, local-only rendering assets. No npm scripts are executed."""
from pathlib import Path
import base64
import hashlib
import io
import tarfile
import urllib.request

LIBS = {
    "katex/-/katex-0.16.25": ("woHRUZ/iF23GBP1dkDQMh1QBad9dmr8/PAwNA54VrSOVYgI12MAcE14TqnDdQOdzyEonGzMepYnqBMYdsoAr8Q==",
        ["dist/katex.min.js","dist/katex.min.css","dist/contrib/auto-render.min.js"]),
    "@highlightjs/cdn-assets/-/cdn-assets-11.11.1": ("VEPdHzwelZ12hEX18BHduqxMZGolcUsrbeokHYxOUIm8X2+M7nx5QPtPeQgRxR9XjhdLv4/7DD5BWOlSrJ3k7Q==",
        ["highlight.min.js","styles/github.min.css"]),
    "markdown-it/-/markdown-it-14.1.1": ("BuU2qnTti9YKgK5N+IeMubp14ZUKUUw7yeJbkjtosvHiP0AZ5c8IAgEMk79D0eC8F23r4Ac/q8cAIFdm2FtyoA==",
        ["dist/markdown-it.min.js"]),
}


def install(root):
    root.mkdir(exist_ok=True,parents=True)
    for pkg,(digest,files) in LIBS.items():
        tag=pkg.split("/")[-1]
        cache=root/(tag+".tgz")
        data=cache.read_bytes() if cache.exists() else b""
        if hashlib.sha512(data).digest()!=base64.b64decode(digest):
            with urllib.request.urlopen("https://registry.npmjs.org/"+pkg+".tgz",timeout=45) as response:
                data=response.read()
            if hashlib.sha512(data).digest()!=base64.b64decode(digest):
                raise ValueError("Checksum mismatch for "+tag)
            cache.write_bytes(data)
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for member in archive:
                name=member.name.removeprefix("package/")
                target=root/Path(name).name
                if name.startswith("dist/fonts/") and name.endswith(".woff2"):
                    target=root/"fonts"/Path(name).name
                elif name.lower() in ("license","license.md","license.txt"):
                    target=root/(tag+"-license.txt")
                elif name not in files:
                    continue
                if member.isfile():
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(archive.extractfile(member).read())
        for item in files:
            if not (root/Path(item).name).exists():
                raise ValueError("Missing "+item)
        print(tag,"ready")


if __name__=="__main__":
    install(Path(__file__).parent/".local"/"render")
