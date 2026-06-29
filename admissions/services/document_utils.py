import re
from pathlib import Path
from urllib.parse import urlparse


def build_storage_path(source, url, digest, content_type):
    parsed = urlparse(url)
    suffix = Path(parsed.path).suffix
    if not suffix:
        suffix = ".html" if "html" in content_type else ".bin"
    return Path("raw") / source.source_type / f"{source.id}_{digest[:16]}{suffix}"


def document_title(source, content, content_type):
    if "html" not in content_type:
        return source.title
    text = content[:20000].decode("utf-8", errors="ignore")
    match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return source.title
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    return title or source.title
