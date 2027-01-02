"""Copy every catalogue photo into the storefront's own files. Safe to run again.

Run from backend/ with ImageMagick 7 installed: python -m tori.fetch_catalogue_photos
Each photo keeps its origin in source_url; url points at our copy.
"""

import hashlib
import json
import subprocess
from http.client import HTTPMessage
from pathlib import Path
from typing import IO
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

repository = Path(__file__).resolve().parents[2]
public = repository / "frontend" / "public"
catalogue = repository / "backend" / "data" / "catalogue-real.json"
allowed_hosts = {
    "bizweb.dktcdn.net",
    "cdn.hstatic.net",
    "cdn11.bigcommerce.com",
    "dassets.shimano.com",
    "dma.canyon.com",
    "images2.giant-bicycles.com",
    "product.hstatic.net",
    "resources.specialized.com",
    "www.topeak.com",
}
# giant.vn serves an expired certificate. Its photos are not fetched: the cut-out
# already in the repository stands in for them.
cutout_host = "giant.vn"
max_source_bytes = 10 * 1024 * 1024


def check_source(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in allowed_hosts:
        raise ValueError(f"Photo source is not an allowed HTTPS host: {url}")
    return url


def image_format(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    raise ValueError("Photo is not a JPEG, PNG, GIF or WebP image")


class AllowedRedirects(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        check_source(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str) -> bytes:
    request = Request(
        quote(check_source(url), safe=":/?&=%,;@+~"),
        headers={"User-Agent": "catalogue-photo-fetch/1.0"},
    )
    with build_opener(AllowedRedirects).open(request, timeout=60) as response:
        content: bytes = response.read(max_source_bytes + 1)
    if len(content) > max_source_bytes:
        raise ValueError(f"Photo is larger than 10 MiB: {url}")
    return content


def convert(content: bytes, *, pad: bool) -> bytes:
    """White background, at most 1200 px, WebP. Cut-outs also get an 8:5 margin."""
    margin = (
        ["-bordercolor", "white", "-border", "6%", "-gravity", "center"]
        + ["-extent", "%[fx:max(w,h*1.6)]x%[fx:max(h,w/1.6)]"]
        if pad
        else []
    )
    return subprocess.run(
        ["magick", f"{image_format(content)}:-[0]", "-auto-orient", "-strip"]
        + ["-colorspace", "sRGB", "-background", "white", "-alpha", "remove"]
        + margin
        + ["-resize", "1200x1200>", "-quality", "72", "webp:-"],
        input=content,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout


# The row of photo buttons shows the smallest, a phone or a small stage the other.
copies = {"160": "160x160>", "720": "720x>"}


def smaller(image: bytes, size: str) -> bytes:
    return subprocess.run(
        ["magick", "webp:-", "-resize", size, "-quality", "72", "webp:-"],
        input=image,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout


def main() -> None:
    records = json.loads(catalogue.read_text(encoding="utf-8"))
    for record in records:
        slug = record["id"]
        cutout = public / "cutouts" / f"{slug}.webp"
        kept: list[dict[str, str | None]] = []
        cutout_used = False
        for photo in record["photos"]:
            source = photo.get("source_url") or photo["url"]
            stored = photo["url"].startswith("/") and (public / photo["url"][1:])
            from_cutout = urlsplit(source).netloc == cutout_host
            if from_cutout:
                # One cut-out per product, so the other photos of that shop are dropped.
                if cutout_used or not (cutout.is_file() or stored and stored.is_file()):
                    continue
                cutout_used = True
            if not (stored and stored.is_file()):
                content = cutout.read_bytes() if from_cutout else fetch(source)
                image = convert(content, pad=from_cutout)
                name = f"{hashlib.sha256(image).hexdigest()[:16]}.webp"
                (public / "photos" / slug).mkdir(parents=True, exist_ok=True)
                (public / "photos" / slug / name).write_bytes(image)
                photo = {
                    **photo,
                    "url": f"/photos/{slug}/{name}",
                    "source_url": source,
                }
                photo.pop("local_file", None)
            file = public / photo["url"][1:]
            for suffix, size in copies.items():
                copy = file.with_name(f"{file.stem}-{suffix}.webp")
                if not copy.is_file():
                    copy.write_bytes(smaller(file.read_bytes(), size))
            kept.append(photo)
        record["photos"] = kept
        if not kept and "photos" not in record["missing"]:
            record["missing"].append("photos")
        catalogue.write_text(
            json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{slug}: {len(kept)} photos")


if __name__ == "__main__":
    main()
