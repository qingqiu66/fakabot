"""管理后台认证：ML-DSA（后量子签名）+ scrypt 密码哈希。

- 密码：scrypt 慢哈希校验（抗暴力破解，量子下仍安全；密码不可逆加密）
- 临时链接 / 会话：ML-DSA-65 数字签名，防伪造、防篡改
"""
import base64
import hashlib
import logging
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


# ---------- 登录失败限流（内存计数，够单实例用，不引 Redis） ----------

LOGIN_MAX_FAILS = 5          # 窗口内允许的失败次数
LOGIN_WINDOW_S = 15 * 60     # 计数窗口
LOGIN_LOCK_S = 15 * 60       # 触发上限后的锁定时长

_fails: dict[str, list[float]] = {}
_locks: dict[str, float] = {}


def _prune(now: float) -> None:
    if len(_fails) < 512:
        return
    for ip in [k for k, v in _fails.items() if not v or now - v[-1] > LOGIN_WINDOW_S]:
        _fails.pop(ip, None)
    for ip, until in list(_locks.items()):
        if until <= now:
            _locks.pop(ip, None)


def login_lock_remaining(ip: str) -> int:
    """该 IP 还要锁多少秒；0 = 没锁。"""
    now = time.time()
    until = _locks.get(ip, 0.0)
    if until > now:
        return int(until - now) + 1
    if until:
        _locks.pop(ip, None)
    return 0


def note_login_failure(ip: str) -> int:
    """记一次密码错误，返回窗口内累计次数；达到上限就上锁并返回 0（0 表示已锁定）。"""
    now = time.time()
    _prune(now)
    hits = [t for t in _fails.get(ip, []) if now - t < LOGIN_WINDOW_S]
    hits.append(now)
    if len(hits) >= LOGIN_MAX_FAILS:
        _locks[ip] = now + LOGIN_LOCK_S
        _fails.pop(ip, None)
        return 0
    _fails[ip] = hits
    return len(hits)


def login_fail_count(ip: str) -> int:
    now = time.time()
    return len([t for t in _fails.get(ip, []) if now - t < LOGIN_WINDOW_S])


def clear_login_failures(ip: str) -> None:
    _fails.pop(ip, None)
    _locks.pop(ip, None)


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
    """生成登录链接令牌（存 DB）。

    规则：**同一个人只保留一条有效链接** —— 发新的，旧的立刻失效；
    另外 24 小时后自动过期（ADMIN_TOKEN_TTL_HOURS）。
    """
    token = secrets.token_urlsafe(32)
    exp = int(time.time()) + ADMIN_TOKEN_TTL_HOURS * 3600
    killed = db.create_admin_link(token, tg_id, exp)
    when = time.strftime("%m-%d %H:%M", time.localtime(exp))
    db.log_action(
        "admin.link",
        "admin",
        f"签发登录链接，{when} 过期" + (f"，作废旧链接 {killed} 条" if killed else ""),
        f"tg{tg_id}",
    )
    if killed:
        logging.info("旧的登录链接已作废 %d 条（tg=%s）", killed, tg_id)
    return token


def link_expires_at(token: str) -> int:
    """这条链接什么时候过期（epoch 秒）；查不到返回 0。"""
    row = db.get_admin_link(token) if token else None
    return int(row["expires_at"]) if row else 0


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
