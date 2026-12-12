"""管理后台认证：ML-DSA（后量子签名）+ scrypt 密码哈希。

- 密码：scrypt 慢哈希校验（抗暴力破解，量子下仍安全；密码不可逆加密）
- 临时链接 / 会话：ML-DSA-65 数字签名，防伪造、防篡改
"""
import base64
import hashlib
import secrets
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import mldsa

import db
from config import ADMIN_PASSWORD, ADMIN_TOKEN_TTL_HOURS, DB_PATH

_KEY_DIR = Path(DB_PATH).parent
_SEED_FILE = _KEY_DIR / "admin_seed.bin"

# scrypt 参数（N=2^14 兼顾安全与登录速度）
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT = b"fakabot-admin-v1"

_priv_key: mldsa.MLDSA65PrivateKey | None = None
_pw_hash: bytes | None = None


def _load_or_create_key() -> mldsa.MLDSA65PrivateKey:
    _KEY_DIR.mkdir(parents=True, exist_ok=True)
    if _SEED_FILE.exists():
        seed = _SEED_FILE.read_bytes()
        if len(seed) == 32:
            return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed)
    seed = secrets.token_bytes(32)
    _SEED_FILE.write_bytes(seed)
    return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed)


def _key() -> mldsa.MLDSA65PrivateKey:
    global _priv_key
    if _priv_key is None:
        _priv_key = _load_or_create_key()
    return _priv_key


def _hash(pw: str) -> bytes:
    return hashlib.scrypt(
        pw.encode("utf-8"),
        salt=_SALT,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )


def _hash_with_salt(pw: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        pw.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )


def verify_password(pw: str) -> bool:
    """优先校验数据库里改过的密码，否则用 .env 的 ADMIN_PASSWORD。"""
    stored = db.get_setting("admin_password_hash")
    if stored:
        try:
            salt_hex, hash_hex = stored.split(":", 1)
            actual = _hash_with_salt(pw, bytes.fromhex(salt_hex))
            return secrets.compare_digest(actual, bytes.fromhex(hash_hex))
        except Exception:
            return False
    global _pw_hash
    if _pw_hash is None:
        _pw_hash = _hash(ADMIN_PASSWORD)
    return secrets.compare_digest(_hash(pw), _pw_hash)


def set_password(new_pw: str) -> None:
    """把新密码（scrypt + 随机盐）写入数据库，覆盖 .env 默认值。"""
    salt = secrets.token_bytes(16)
    h = _hash_with_salt(new_pw, salt)
    db.set_setting("admin_password_hash", salt.hex() + ":" + h.hex())


def make_token(tg_id: int) -> str:
    """生成 ML-DSA 签名的临时令牌（payload = tg_id:exp）。"""
    exp = int(time.time()) + ADMIN_TOKEN_TTL_HOURS * 3600
    payload = f"{tg_id}:{exp}".encode()
    sig = _key().sign(payload)
    return (
        base64.urlsafe_b64encode(payload).decode()
        + "."
        + base64.urlsafe_b64encode(sig).decode()
    )


def verify_token(token: str) -> int | None:
    """验证签名与有效期，返回 tg_id；无效返回 None。"""
    try:
        p_b64, s_b64 = token.split(".", 1)
        payload = base64.urlsafe_b64decode(p_b64)
        sig = base64.urlsafe_b64decode(s_b64)
        _key().public_key().verify(sig, payload)
        tg_id_s, exp_s = payload.decode().split(":")
        if int(exp_s) < time.time():
            return None
        return int(tg_id_s)
    except Exception:
        return None


def make_link_token(tg_id: int) -> str:
    """生成短随机链接令牌（存 DB，24h 有效），用于 /admin 链接。"""
    token = secrets.token_urlsafe(32)
    exp = int(time.time()) + ADMIN_TOKEN_TTL_HOURS * 3600
    db.create_admin_link(token, tg_id, exp)
    return token


def verify_link_token(token: str) -> int | None:
    """验证链接令牌（查 DB + 过期检查），返回 tg_id。"""
    if not token:
        return None
    row = db.get_admin_link(token)
    if not row:
        return None
    if row["expires_at"] < time.time():
        return None
    return row["tg_id"]


def make_session(tg_id: int) -> str:
    """生成会话：短随机 token（放 cookie），ML-DSA 签名存 DB 防篡改。"""
    token = secrets.token_urlsafe(32)
    exp = int(time.time()) + ADMIN_TOKEN_TTL_HOURS * 3600
    payload = f"{token}:{tg_id}:{exp}".encode()
    sig = base64.urlsafe_b64encode(_key().sign(payload)).decode()
    db.create_admin_session(token, tg_id, exp, sig)
    return token


def verify_session(token: str) -> int | None:
    """验证会话：查 DB + ML-DSA 验签 + 过期检查，返回 tg_id。"""
    if not token:
        return None
    row = db.get_admin_session(token)
    if not row:
        return None
    if row["expires_at"] < time.time():
        return None
    try:
        payload = f"{token}:{row['tg_id']}:{row['expires_at']}".encode()
        sig = base64.urlsafe_b64decode(row["signature"])
        _key().public_key().verify(sig, payload)
    except Exception:
        return None
    return row["tg_id"]
