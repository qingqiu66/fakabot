"""收款二维码：本地生成 PNG，不依赖浏览器 / Pillow。

用 segno（纯 Python，零依赖），比无头 Chrome 截图轻三个数量级。
"""
import io
import logging

try:
    import segno
except Exception:  # noqa: BLE001 - 没装就退回发文字
    segno = None


def available() -> bool:
    return segno is not None


def address_png(address: str, scale: int = 9) -> bytes | None:
    """把收款地址编码成 PNG。失败返回 None（调用方退回发文字地址）。"""
    addr = str(address or "").strip()
    if not addr or segno is None:
        return None
    try:
        # error="m"（15% 容错）：手机扫屏幕时反光/摩尔纹更稳，码也不至于变太大
        qr = segno.make(addr, error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=scale, border=2, dark="#0b1020")
        return buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        logging.warning("二维码生成失败: %s", exc)
        return None
