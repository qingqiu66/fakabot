"""商品图片：外链 / 本地上传二选一，统一成 aiogram 能直接发的东西。

- 外链（http/https）：交给 Telegram 自己抓，省带宽；
- 本地上传：存 data/uploads/，发送时读字节上传（Telegram 抓不到 127.0.0.1）。
"""
import hashlib
import logging
from pathlib import Path

from aiogram.types import BufferedInputFile

from config import DB_PATH

UPLOAD_DIR = Path(DB_PATH).parent / "uploads"
MAX_BYTES = 5 * 1024 * 1024          # Telegram 图片上限 10MB，这里留一半
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}


# 图片的「魔数」：只收这几种真图片，防止把任意文件改成 .png 混进来
_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"RIFF", ".webp"),          # RIFF....WEBP，下面再确认一次
)


def sniff_image(data: bytes) -> str:
    """看文件头判断真实类型，返回扩展名；认不出来抛 ValueError。"""
    if len(data) < 12:
        raise ValueError("文件太小，不像图片")
    for magic, ext in _MAGIC:
        if data.startswith(magic):
            if ext == ".webp" and data[8:12] != b"WEBP":
                continue
            return ext
    raise ValueError("文件内容不是图片（只看后缀不行）")


def save_upload(filename: str, data: bytes) -> str:
    """保存上传的图片，返回可直接存进 products.image_url 的路径。

    按内容哈希命名：同一张图重复上传不会堆文件。
    后缀以**文件头**为准，不看用户传来的文件名 —— 防止 x.php/.svg 之类混进 /uploads/。
    """
    if not data:
        raise ValueError("空文件")
    if len(data) > MAX_BYTES:
        raise ValueError("图片超过 5MB，压一下再传")
    ext = sniff_image(data)
    if ext not in ALLOWED_EXT:
        raise ValueError("只支持 jpg / png / webp")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(data).hexdigest()[:16]
    name = f"{digest}{ext}"
    target = UPLOAD_DIR / name
    if not target.exists():
        target.write_bytes(data)
        try:
            target.chmod(0o644)     # 静态目录要能被 aiohttp 读，但不给执行位
        except OSError:
            pass
    return f"/uploads/{name}"


def local_path(url: str) -> Path | None:
    """/uploads/xxx.png → 磁盘路径；不是本地上传就返回 None。"""
    u = str(url or "").strip()
    if not u.startswith("/uploads/"):
        return None
    name = Path(u).name
    if not name or "/" in name or ".." in name:
        return None
    return UPLOAD_DIR / name


def photo_source(image_url: str):
    """转成 send_photo 能吃的参数：URL 字符串 / BufferedInputFile；没有图返回 None。"""
    url = str(image_url or "").strip()
    if not url:
        return None
    low = url.lower()
    if low.startswith("http://") or low.startswith("https://"):
        return url
    path = local_path(url)
    if path is None or not path.exists():
        logging.warning("商品图片不存在: %s", url)
        return None
    try:
        return BufferedInputFile(path.read_bytes(), filename=path.name)
    except Exception as exc:  # noqa: BLE001
        logging.warning("读取商品图片失败 %s: %s", url, exc)
        return None
