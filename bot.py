from __future__ import annotations
import os
import re
import json
import time
import uuid
import urllib.parse
import datetime
import logging
import requests
import io
import html
import random
import hashlib
import subprocess
import tempfile
import threading

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)
from telegram.constants import ParseMode

# =====================================================================
# CẤU HÌNH BOT & NGÂN HÀNG (MB BANK - PHAM MINH HIEU)
# =====================================================================
BOT_TOKEN = "8229251775:AAGUB6CU2DP9cKoqb-ITXnWtSMERriqcRCg"
ADMIN_IDS = [
    5327204010,
    6746223683,
    8927135179
]

BANK_ID = "MB"            # Ngân hàng Quân Đội (MB Bank)
BANK_ACCOUNT = "4583868386"
BANK_HOLDER = "PHAM MINH HIEU"
RATE_PER_POINT = 10000    # 1 điểm = 10,000 VNĐ

# LINK TẢI PROFILE CẤU HÌNH LOCKET GOLD CHO KHÁCH HÀNG (MEDIAFIRE)
MOBILECONFIG_URL = "https://locketgold.phamminhhieu2711.workers.dev/"

# NHÓM ZALO THÔNG BÁO 
ZALO_GROUP_URL = "https://zalo.me/g/afqvdp864"

# BẢNG GIÁ GÓI GOLD
AI_FILTER_PACKAGES = {
    "ai_7": {
        "name": "Gói 7 Lượt AI",
        "credits": 7,
        "amount": 5000,
        "desc": "5,000đ = 7 lượt",
    },
    "ai_15": {
        "name": "Gói 15 Lượt AI",
        "credits": 15,
        "amount": 10000,
        "desc": "10,000đ = 15 lượt",
    },
    "ai_50": {
        "name": "Gói 50 Lượt AI",
        "credits": 50,
        "amount": 30000,
        "desc": "30,000đ = 50 lượt",
    },
}

PRICING = {
    "1m": {
        "name": "1 Tháng",
        "points": 1,
        "days": 30,
        "desc": "1 điểm (~10,000đ)"
    },
    "1y": {
        "name": "1 Năm",
        "points": 5,
        "days": 365,
        "desc": "5 điểm (~50,000đ)"
    },
    "vv": {
        "name": "Vĩnh Viễn",
        "points": 8,
        "days": None,
        "desc": "8 điểm (~80,000đ)"
    }
}

# SERVER API URL ĐỂ ĐỒNG BỘ VPS SERVER (Cổng 8080)
SERVER_API_URL = os.environ.get("SERVER_API_URL", "http://127.0.0.1:8080")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_DB_FILE = os.path.join(BASE_DIR, "users_db.json")
CTV_DB_FILE = os.path.join(BASE_DIR, "ctv_db.json")
SESSIONS_DB_FILE = os.path.join(BASE_DIR, "locket_sessions.json")

# FIREBASE & LOCKET API CONFIG
FIREBASE_API_KEY = "AIzaSyCQngaaXQIfJaH0aS2l7REgIjD7nL431So"
APP_CHECK_TOKEN = (
    "eyJraWQiOiJBNzFLSHciLCJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiJ9."
    "eyJzdWIiOiIxOjY0MTAyOTA3NjA4Mzppb3M6Y2M4ZWI0NjI5MGQ2OWIyMzRmYTYwNiIsImF1ZCI6WyJwcm9qZWN0cy82NDEwMjkwNzYwODMiLCJwcm9qZWN0cy9sb2NrZXQtNDI1MmEiXSwicHJvdmlkZXIiOiJkZXZpY2VfY2hlY2tfZGV2aWNlX2lkZW50aWZpY2F0aW9uIiwiaXNzIjoiaHR0cHM6Ly9maXJlYmFzZWFwcGNoZWNrLmdvb2dsZWFwaXMuY29tLzY0MTAyOTA3NjA4MyIsImV4cCI6MTc5MTM3Njg0MywiaWF0IjoxNzkxMzczMjQzLCJqdGkiOiI2aEk0c1cyd1NGYVByT2t0ZndWQXJwX0FLb2pvaUE2bFNfTVZobmtxMzhzIn0."
    "CkS7tc9egeK9G_sjMFgsM5ArTOmrd"
)
FIREBASE_AUTH_HEADERS = {
    "Accept": "*/*",
    "Accept-Language": "en",
    "Content-Type": "application/json",
    "User-Agent": "FirebaseAuth.iOS/10.23.1 com.locket.Locket/1.82.0 iPhone/18.0 hw/iPhone12_1",
    "X-Client-Version": "iOS/FirebaseSDK/10.23.1/FirebaseCore-iOS",
    "X-Firebase-GMPID": "1:641029076083:ios:cc8eb46290d69b234fa606",
    "X-Ios-Bundle-Identifier": "com.locket.Locket",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger(__name__)

# =====================================================================
# QUẢN LÝ CƠ SỞ DỮ LIỆU CTV & ORDERS (ctv_db.json)
# =====================================================================
def load_ctv_db() -> dict:
    default_db = {
        "admin_ids": ADMIN_IDS,
        "ctvs": {},
        "topup_orders": {},
        "video_orders": {}
    }
    if os.path.exists(CTV_DB_FILE):
        try:
            with open(CTV_DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                data.setdefault("admin_ids", ADMIN_IDS)
                data.setdefault("ctvs", {})
                data.setdefault("topup_orders", {})
                data.setdefault("video_orders", {})
                return data
        except Exception as e:
            logger.error(f"Lỗi đọc ctv_db.json: {e}")
    save_ctv_db(default_db)
    return default_db

# =====================================================================
# QUẢN LÝ SESSIONS LOCKET (locket_sessions.json)
# =====================================================================
def load_all_sessions() -> dict:
    if os.path.exists(SESSIONS_DB_FILE):
        try:
            with open(SESSIONS_DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading sessions: {e}")
            return {}
    return {}

def save_all_sessions(sessions: dict):
    try:
        with open(SESSIONS_DB_FILE, "w", encoding="utf-8") as f:
            json.dump(sessions, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error saving sessions: {e}")

def get_user_session(user_id: int) -> dict | None:
    sessions = load_all_sessions()
    return sessions.get(str(user_id))

def save_user_session(user_id: int, session_data: dict):
    sessions = load_all_sessions()
    sessions[str(user_id)] = session_data
    save_all_sessions(sessions)

def delete_user_session(user_id: int) -> bool:
    sessions = load_all_sessions()
    if str(user_id) in sessions:
        del sessions[str(user_id)]
        save_all_sessions(sessions)
        return True
    return False

# =====================================================================
# LOCKET AUTH & TOKEN REFRESH
# =====================================================================
def login_locket_account(email: str, password: str):
    email = email.strip()
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={FIREBASE_API_KEY}"
    req_body = {
        "email": email,
        "password": password,
        "returnSecureToken": True
    }
    try:
        res = requests.post(url, headers=FIREBASE_AUTH_HEADERS, json=req_body, timeout=15)
        data = res.json()
        if not res.ok:
            err_msg = data.get("error", {}).get("message", "Đăng nhập thất bại")
            if any(x in err_msg for x in ["EMAIL_NOT_FOUND", "INVALID_PASSWORD", "INVALID_LOGIN_CREDENTIALS"]):
                err_msg = "Email hoặc mật khẩu không chính xác."
            elif "USER_DISABLED" in err_msg:
                err_msg = "Tài khoản Locket này đã bị vô hiệu hóa."
            elif "TOO_MANY_ATTEMPTS_TRY_LATER" in err_msg:
                err_msg = "Nhập sai quá nhiều lần. Vui lòng thử lại sau một lát."
            return False, None, err_msg
        
        return True, {
            "id_token": data.get("idToken"),
            "refresh_token": data.get("refreshToken"),
            "uid": data.get("localId"),
            "email": data.get("email", email),
            "expires_in": int(data.get("expiresIn", 3600)),
        }, None
    except Exception as e:
        return False, None, f"Lỗi kết nối máy chủ xác thực: {str(e)}"

def refresh_locket_token(refresh_token: str) -> dict | None:
    url = f"https://securetoken.googleapis.com/v1/token?key={FIREBASE_API_KEY}"
    payload = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token
    }
    try:
        res = requests.post(url, headers=FIREBASE_AUTH_HEADERS, json=payload, timeout=15)
        if res.ok:
            data = res.json()
            return {
                "id_token": data.get("id_token"),
                "refresh_token": data.get("refresh_token"),
                "expires_in": int(data.get("expires_in", 3600)),
            }
    except Exception as e:
        logger.error(f"Error refreshing token: {e}")
    return None

def get_valid_token_for_user(user_id: int):
    session = get_user_session(user_id)
    if not session:
        return None, None, None
    
    expires_at = session.get("expires_at", 0)
    now = time.time()
    if now >= (expires_at - 120):
        refresh_token = session.get("refresh_token")
        if refresh_token:
            new_data = refresh_locket_token(refresh_token)
            if new_data:
                session["id_token"] = new_data["id_token"]
                session["refresh_token"] = new_data["refresh_token"]
                session["expires_at"] = now + new_data["expires_in"]
                session["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                save_user_session(user_id, session)
            else:
                logger.warning(f"Could not refresh token for user {user_id}")
    
    return session.get("id_token"), session.get("uid"), session.get("email")

# =====================================================================
# VIDEO PROCESSING & LOCKET UPLOAD
# =====================================================================
def generate_fallback_thumbnail() -> bytes:
    """Tạo thumbnail WebP dự phòng hợp lệ để không bao giờ làm gián đoạn quá trình upload video."""
    try:
        from PIL import Image
        img = Image.new("RGB", (720, 720), (18, 18, 22))
        out = io.BytesIO()
        img.save(out, format="WEBP", quality=80)
        return out.getvalue()
    except Exception as e:
        logger.warning(f"Fallback thumbnail generation failed: {e}")
        return b'RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'

def extract_thumbnail_from_video(video_bytes: bytes) -> bytes:
    # 1. Thử dùng ffmpeg với tempfile (tránh lỗi seek trên stream pipe đối với video iPhone)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(video_bytes)
            tmp_path = f.name
        
        proc = subprocess.run(
            ["ffmpeg", "-y", "-ss", "00:00:00.5", "-i", tmp_path, "-vframes", "1", "-f", "image2", "-c:v", "libwebp", "-q:v", "85", "pipe:1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        if proc.stdout and len(proc.stdout) > 50:
            return proc.stdout
    except Exception as e:
        logger.warning(f"ffmpeg extraction with tempfile failed: {e}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    # 2. Thử ffmpeg qua pipe
    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", "pipe:0", "-ss", "00:00:00.1", "-vframes", "1", "-f", "image2", "-c:v", "libwebp", "-q:v", "85", "pipe:1"],
            input=video_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        if proc.stdout and len(proc.stdout) > 50:
            return proc.stdout
    except Exception as e:
        logger.warning(f"ffmpeg pipe extraction failed: {e}")

    # 3. Thử thư viện av (PyAV)
    try:
        import av
        inp = io.BytesIO(video_bytes)
        container = av.open(inp)
        if container.streams.video:
            stream = container.streams.video[0]
            for frame in container.decode(stream):
                img = frame.to_image()
                out = io.BytesIO()
                img.save(out, format="WEBP", quality=85)
                val = out.getvalue()
                if val and len(val) > 50:
                    return val
    except Exception as e:
        logger.warning(f"av extraction failed: {e}")

    # 4. Fallback tạo thumbnail hợp lệ để luôn đảm bảo video được upload lên Locket
    logger.info("Sử dụng thumbnail fallback cho video.")
    return generate_fallback_thumbnail()

def check_video_duration(video_bytes: bytes) -> float:
    # 1. Thử ffprobe với file tạm
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(video_bytes)
            tmp_path = f.name
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", tmp_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        out_str = proc.stdout.decode().strip()
        if out_str:
            return float(out_str)
    except Exception as e:
        logger.warning(f"ffprobe duration check failed: {e}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    # 2. Thử thư viện av
    try:
        import av
        inp = io.BytesIO(video_bytes)
        container = av.open(inp)
        if container.duration:
            return float(container.duration / 1000000.0)
        elif len(container.streams.video) > 0:
            st = container.streams.video[0]
            if st.duration and st.time_base:
                return float(st.duration * st.time_base)
    except Exception:
        pass
    return 0.0


def compress_video_if_needed(video_bytes: bytes, duration: float = 30.0, max_size_bytes: int = 5_200_000) -> tuple[bytes, bool]:
    """
    Tự động nén video nếu dung lượng vượt quá giới hạn của Firebase Storage Locket (5.5MB).
    Trả về (compressed_bytes, was_compressed).
    """
    if len(video_bytes) <= max_size_bytes:
        return video_bytes, False

    logger.info(f"Video size ({len(video_bytes)} bytes ~ {len(video_bytes)/1024/1024:.2f}MB) vượt ngưỡng an toàn {max_size_bytes} bytes. Tiến hành nén bằng ffmpeg...")
    
    in_tmp = None
    out_tmp = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(video_bytes)
            in_tmp = f.name

        out_tmp = in_tmp + "_compressed.mp4"

        # Đặt mục tiêu kích thước ~ 4.2 MB để chắc chắn < 5.0 MB an toàn với Locket
        target_bytes = 4.2 * 1024 * 1024
        dur = max(1.0, duration)
        total_bitrate = int((target_bytes * 8) / dur)
        audio_bitrate = 64000
        video_bitrate = max(250000, total_bitrate - audio_bitrate)

        cmd = [
            "ffmpeg", "-y", "-i", in_tmp,
            "-c:v", "libx264", "-preset", "veryfast",
            "-b:v", str(video_bitrate),
            "-maxrate", str(int(video_bitrate * 1.25)),
            "-bufsize", str(int(video_bitrate * 2)),
            "-vf", r"scale=min(720\,iw):-2",
            "-c:a", "aac", "-b:a", "64k",
            "-movflags", "+faststart",
            out_tmp
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        if res.returncode == 0 and os.path.exists(out_tmp) and os.path.getsize(out_tmp) > 0:
            compressed_sz = os.path.getsize(out_tmp)
            logger.info(f"Nén video thành công: {len(video_bytes)/1024/1024:.2f}MB -> {compressed_sz/1024/1024:.2f}MB")
            with open(out_tmp, "rb") as f:
                compressed_bytes = f.read()
            return compressed_bytes, True
        else:
            logger.warning(f"ffmpeg nén video thất bại (code {res.returncode}): {res.stderr.decode(errors='ignore')[-300:]}")
    except Exception as e:
        logger.error(f"Lỗi khi nén video bằng ffmpeg: {e}")
    finally:
        for p in [in_tmp, out_tmp]:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    return video_bytes, False


def upload_to_firebase_storage(bucket: str, path: str, data_bytes: bytes, content_type: str, id_token: str) -> str:
    encoded_name = urllib.parse.quote(path, safe="")
    url = f"https://firebasestorage.googleapis.com/v0/b/{bucket}/o?uploadType=media&name={encoded_name}"
    headers = {
        "Authorization": f"Bearer {id_token}",
        "Content-Type": content_type,
    }
    response = requests.post(url, headers=headers, data=data_bytes, timeout=90)
    if not response.ok:
        raise Exception(f"Firebase Storage upload ({bucket}) thất bại: {response.text}")
    res_data = response.json()
    token = res_data.get("downloadTokens", "")
    return f"https://firebasestorage.googleapis.com/v0/b/{bucket}/o/{encoded_name}?alt=media&token={token}"

def upload_video_moment(id_token: str, uid: str, video_bytes: bytes, caption: str = "") -> dict:
    thumb_bytes = extract_thumbnail_from_video(video_bytes)
    moment_id = uuid.uuid4().hex[:20]

    thumb_path = f"users/{uid}/moments/thumbnails/{moment_id}.webp"
    thumbnail_url = upload_to_firebase_storage(
        bucket="locket-img",
        path=thumb_path,
        data_bytes=thumb_bytes,
        content_type="image/webp",
        id_token=id_token
    )

    video_path = f"users/{uid}/moments/videos/{moment_id}.mp4"
    video_url = upload_to_firebase_storage(
        bucket="locket-video",
        path=video_path,
        data_bytes=video_bytes,
        content_type="video/mp4",
        id_token=id_token
    )

    md5_hash = hashlib.md5(video_bytes).hexdigest()
    moment_payload = {
        "thumbnail_url": thumbnail_url,
        "video_url": video_url,
        "md5": md5_hash,
        "recipients": [],
        "sent_to_all": True,
        "sent_to_self_only": False,
        "show_personally": False,
        "caption": caption.strip() if caption else None
    }
    moment_payload = {k: v for k, v in moment_payload.items() if v is not None}

    post_url = "https://api.locketcamera.com/postMomentV2"
    headers = {
        "Authorization": f"Bearer {id_token}",
        "X-Firebase-AppCheck": APP_CHECK_TOKEN,
        "Content-Type": "application/json",
        "User-Agent": "com.locket.Locket/2.68.0 iPhone/26.3.1 hw/iPhone14_8",
    }
    res = requests.post(post_url, headers=headers, json={"data": moment_payload}, timeout=30)
    if not res.ok:
        raise Exception(f"Lỗi đăng Moment Locket ({res.status_code}): {res.text}")

    return {
        "thumbnail_url": thumbnail_url,
        "video_url": video_url,
        "thumb_bytes": thumb_bytes,
        "data": res.json()
    }

def save_ctv_db(data: dict):
    try:
        with open(CTV_DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Lỗi ghi ctv_db.json: {e}")

def get_or_create_ctv(user_id: int, name: str = "", username: str = "") -> dict:
    db = load_ctv_db()
    uid_str = str(user_id)
    is_admin = user_id in db.get("admin_ids", ADMIN_IDS)
    
    if uid_str not in db["ctvs"]:
        db["ctvs"][uid_str] = {
            "name": name or f"User {uid_str}",
            "username": username or "",
            "points": 999999 if is_admin else 0,
            "total_spent": 0,
            "is_admin": is_admin,
            "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        save_ctv_db(db)
    else:
        # Cập nhật tên/username mới nhất nếu có
        updated = False
        if name and db["ctvs"][uid_str].get("name") != name:
            db["ctvs"][uid_str]["name"] = name
            updated = True
        if username and db["ctvs"][uid_str].get("username") != username:
            db["ctvs"][uid_str]["username"] = username
            updated = True
        if is_admin and not db["ctvs"][uid_str].get("is_admin"):
            db["ctvs"][uid_str]["is_admin"] = True
            db["ctvs"][uid_str]["points"] = max(db["ctvs"][uid_str].get("points", 0), 999999)
            updated = True
        if updated:
            save_ctv_db(db)
            
    return db["ctvs"][uid_str]

# =====================================================================
# QUẢN LÝ CƠ SỞ DỮ LIỆU USERS (users_db.json & API SYNC)
# =====================================================================
_USERS_DB_LOCK = threading.RLock()

def load_users_db() -> dict:
    with _USERS_DB_LOCK:
        if os.path.exists(USERS_DB_FILE):
            for attempt in range(3):
                try:
                    with open(USERS_DB_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        data.setdefault("config", {}).setdefault("mode", "whitelist_only")
                        data.setdefault("users", {})
                        return data
                except Exception as e:
                    if attempt < 2:
                        time.sleep(0.02)
                    else:
                        logger.warning(f"Lỗi đọc users_db.json: {e}")
        return {"config": {"mode": "whitelist_only"}, "users": {}}

def save_users_db(data: dict):
    with _USERS_DB_LOCK:
        tmp_path = None
        try:
            db_dir = os.path.dirname(USERS_DB_FILE) or BASE_DIR
            os.makedirs(db_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=db_dir,
                prefix=".users_db_bot_",
                suffix=".tmp",
                delete=False
            ) as tf:
                tmp_path = tf.name
                json.dump(data, tf, ensure_ascii=False, indent=2)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, USERS_DB_FILE)
        except Exception as e:
            logger.error(f"Lỗi ghi users_db.json: {e}")
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

def get_ai_credits(uid: str) -> int:
    """Lấy số lượt filter AI còn lại của user."""
    if not uid:
        return 0
    try:
        db = load_users_db()
        users = db.get("users", {})
        u = users.get(uid)
        if not u:
            clean = str(uid).strip().lstrip("@").lower()
            for k, val in users.items():
                if str(val.get("name", "")).strip().lstrip("@").lower() == clean:
                    u = val
                    break
        if u:
            return int(u.get("ai_credits", 0) or 0)
    except Exception as e:
        logger.warning(f"Lỗi lấy lượt AI: {e}")
    return 0

def sync_ai_credits_to_server(uid: str, delta: int, name: str = "", note: str = ""):
    """Đồng bộ số lượt AI lên server API local."""
    try:
        url = f"{SERVER_API_URL}/api/admin/users/ai-credits"
        requests.post(url, json={"uid": uid, "delta": delta, "name": name, "note": note}, timeout=5)
    except Exception:
        pass

def add_ai_credits(uid: str, delta: int, name: str = "", note: str = "") -> tuple[int, dict]:
    """Cộng hoặc trừ lượt AI cho user."""
    try:
        with _USERS_DB_LOCK:
            db = load_users_db()
            users = db.setdefault("users", {})
            now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if uid not in users:
                users[uid] = {
                    "name": name or f"User {uid[:6]}",
                    "status": "active",
                    "package_id": "ai_credit",
                    "package_name": "✨ Lượt Filter AI",
                    "client_type": "bot",
                    "expires_at": "9999-09-09T09:09:09Z",
                    "created_at": now_str,
                    "last_seen": now_str,
                    "ip_locked": False,
                    "ai_credits": max(0, delta),
                    "ai_credits_used": 0,
                    "ai_credits_purchased": max(0, delta),
                    "note": note
                }
                save_users_db(db)
                result_credits = users[uid]["ai_credits"]
                result_user = dict(users[uid])
            else:
                u = users[uid]
                cur = int(u.get("ai_credits", 0) or 0)
                new_credits = max(0, cur + delta)
                u["ai_credits"] = new_credits
                if delta > 0:
                    u["ai_credits_purchased"] = int(u.get("ai_credits_purchased", 0) or 0) + delta
                if name and not u.get("name"):
                    u["name"] = name
                if note:
                    u["note"] = note
                save_users_db(db)
                result_credits = new_credits
                result_user = dict(u)
        sync_ai_credits_to_server(uid, delta, name=name, note=note)
        return result_credits, result_user
    except Exception as e:
        logger.error(f"Lỗi cộng lượt AI: {e}")
        return 0, {}

def consume_ai_credit(uid: str, amount: int = 1) -> tuple[bool, int]:
    """Trừ 1 lượt AI khi người dùng chụp ảnh/dùng filter."""
    if not uid:
        return False, 0
    try:
        db = load_users_db()
        users = db.setdefault("users", {})
        u = users.get(uid)
        if not u:
            clean = str(uid).strip().lstrip("@").lower()
            for k, val in users.items():
                if str(val.get("name", "")).strip().lstrip("@").lower() == clean:
                    u = val
                    uid = k
                    break
        if not u:
            return False, 0
        cur = int(u.get("ai_credits", 0) or 0)
        if cur < amount:
            return False, cur
        new_val = cur - amount
        u["ai_credits"] = new_val
        u["ai_credits_used"] = int(u.get("ai_credits_used", 0) or 0) + amount
        save_users_db(db)
        return True, new_val
    except Exception as e:
        logger.error(f"Lỗi trừ lượt AI: {e}")
        return False, 0

def sync_user_to_server(payload: dict):
    """Đồng bộ thông tin kích hoạt/hủy user lên máy chủ Fly.io."""
    try:
        url = f"{SERVER_API_URL}/api/admin/users/add"
        requests.post(url, json=payload, timeout=5)
    except Exception as e:
        logger.warning(f"Không thể sync API Fly.io ({e}), dữ liệu vẫn lưu ở users_db.json local.")

# =====================================================================
# RESOLVE USERNAME LOCKET -> UID & AVATAR
# =====================================================================
def resolve_locket_username(target: str) -> tuple[str | None, str, str]:
    """
    Nhận diện username hoặc link Locket -> Trả về (uid, avatar_url, clean_username)
    """
    clean = target.strip().lstrip("@")
    clean = re.sub(r"^https?://(?:www\.)?locket\.cam/", "", clean).rstrip("/")
    clean = re.sub(r"^https?://(?:www\.)?locket\.camera/invites/", "", clean).rstrip("/")

    # 1. Nếu người dùng nhập thẳng UID 28 ký tự
    if re.fullmatch(r"^[A-Za-z0-9_-]{20,32}$", clean) and not clean.isalpha():
        # Kiểm tra nếu UID này đã có trong database
        db = load_users_db()
        if clean in db.get("users", {}):
            return clean, "", db["users"][clean].get("name", clean)
        return clean, "", clean

    # 2. Cào thông tin qua trang locket.cam/{clean}
    url = f"https://locket.cam/{clean}"
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.ok:
            html_text = resp.text
            uid = None
            avatar = ""
            
            # Trích xuất UID & avatar từ Firebase Storage URL
            uid_match = re.search(r'firebasestorage\.googleapis\.com(?::443)?/v0/b/locket-img/o/users(?:%2F|/)([^%/]+)', html_text)
            if uid_match:
                uid = uid_match.group(1)
                
            avatar_match = re.search(r'(https://firebasestorage\.googleapis\.com(?::443)?/v0/b/locket-img/o/users[^">\s]+profile_pic[^">\s]*)', html_text)
            if avatar_match:
                avatar = avatar_match.group(1).replace("&amp;", "&")

            if not uid:
                deeplink_match = re.search(r'locket\.camera%2Finvites%2F([A-Za-z0-9]{20,28})', html_text)
                if deeplink_match:
                    uid = deeplink_match.group(1)

            if uid:
                return uid, avatar, clean
    except Exception as e:
        logger.error(f"Lỗi resolve locket username: {e}")

    # 3. Fallback tìm theo tên trong database
    db = load_users_db()
    for u, info in db.get("users", {}).items():
        if info.get("name", "").lower() == clean.lower():
            return u, "", clean

    return None, "", clean

# =====================================================================
# HÀM TẠO MÃ VIETQR CHUẨN
# =====================================================================
def generate_vietqr_url(amount: int, content: str) -> str:
    encoded_content = urllib.parse.quote(content)
    encoded_holder = urllib.parse.quote(BANK_HOLDER)
    return f"https://img.vietqr.io/image/{BANK_ID}-{BANK_ACCOUNT}-compact2.png?amount={amount}&addInfo={encoded_content}&accountName={encoded_holder}"

# =====================================================================
# =====================================================================
# HỆ THỐNG NÚT BẤM (KEYBOARD & MENU CHỨC NĂNG)
# =====================================================================
def get_main_reply_keyboard(is_admin: bool = False) -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton("👑 Kích Hoạt Gold"), KeyboardButton("✨ Mua Lượt Filter AI")],
        [KeyboardButton("💳 Nạp Tiền MB Bank"), KeyboardButton("📹 Đăng Video 30s")],
        [KeyboardButton("🔑 Đăng Nhập Locket"), KeyboardButton("📊 Kiểm Tra Tài Khoản")],
        [KeyboardButton("📥 Hướng Dẫn & Link Cài"), KeyboardButton("🖼️ Đổi Khung Viền")],
        [KeyboardButton("🖼️ Đổi Khung Viền"), KeyboardButton("❌ Hủy Gói Khách")],
        [KeyboardButton("👥 Nhóm CTV Locket")]
    ]
    if is_admin:
        keyboard.append([KeyboardButton("🛠️ Bảng Quản Trị Admin")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_main_inline_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton("🌟 1 Tháng (5.000đ)", callback_data="selectpkg_1m"),
            InlineKeyboardButton("🌟 1 Năm (10.000đ)", callback_data="selectpkg_1y")
        ],
        [
            InlineKeyboardButton("🌟 Vĩnh Viễn (15.000đ)", callback_data="selectpkg_vv")
        ],
        [
            InlineKeyboardButton("✨ Mua Lượt Filter AI (5k / 10k / 30k)", callback_data="ai_filter_menu")
        ],
        [
            InlineKeyboardButton("📹 Up Video 30s (2k)", callback_data="select_up_30s"),
            InlineKeyboardButton("🎥 Up Video 60s (5k)", callback_data="select_up_60s")
        ],
        [
            InlineKeyboardButton("🎬 Menu Đăng Video", callback_data="up_video_prompt"),
            InlineKeyboardButton("🔑 Đăng Nhập Locket", callback_data="locket_login_prompt")
        ],
        [
            InlineKeyboardButton("💳 Nạp Tiền MB Bank", callback_data="quicknap_menu"),
            InlineKeyboardButton("📥 Link & File Cài", callback_data="show_install_guide")
        ],
        [
            InlineKeyboardButton("🖼️ Đổi Khung (/pic)", callback_data="pic_frame_prompt"),
            InlineKeyboardButton("❌ Hủy Gói Khách", callback_data="cancel_gold_prompt")
        ],
        [
            InlineKeyboardButton("📊 Kiểm Tra Tài Khoản", callback_data="check_account_info"),
            InlineKeyboardButton("👥 Nhóm CTV Locket", url=CTV_GROUP_URL)
        ]
    ]
    if is_admin:
        buttons.append([
            InlineKeyboardButton("🛠️ Menu Quản Trị Admin", callback_data="admin_menu")
        ])
    return InlineKeyboardMarkup(buttons)

def get_admin_inline_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton("📋 Xem Danh Sách CTV", callback_data="adm_view_ctvlist"),
            InlineKeyboardButton("🔄 Đổi Chế Độ Server", callback_data="adm_toggle_mode")
        ],
        [
            InlineKeyboardButton("➕ Hướng Dẫn Thêm CTV", callback_data="adm_guide_themctv"),
            InlineKeyboardButton("💰 Hướng Dẫn Điểm", callback_data="adm_guide_diem")
        ],
        [
            InlineKeyboardButton("🎟️ Cộng Lượt Filter AI", callback_data="adm_guide_ai"),
            InlineKeyboardButton("🔍 Kiểm Tra Lượt AI", callback_data="check_ai_credits_prompt")
        ],
        [
            InlineKeyboardButton("🔑 Quản Lý Token Kira AI", callback_data="adm_kira_token_menu")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
        ]
    ]
    return InlineKeyboardMarkup(buttons)

def get_kira_token_inline_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton("➕ Thêm Token Mới", callback_data="adm_kira_add"),
            InlineKeyboardButton("🔄 Đổi Token Tiếp Theo", callback_data="adm_kira_next")
        ],
        [
            InlineKeyboardButton("⚡ Kiểm Tra Token Đang Dùng", callback_data="adm_kira_test"),
            InlineKeyboardButton("📋 Làm Mới Danh Sách", callback_data="adm_kira_token_menu")
        ],
        [
            InlineKeyboardButton("🔙 Quay Lại Menu Admin", callback_data="admin_menu")
        ]
    ]
    return InlineKeyboardMarkup(buttons)

async def show_admin_panel(update_or_query, context: ContextTypes.DEFAULT_TYPE):
    db = load_ctv_db()
    users_db = load_users_db()
    current_mode = users_db.get("config", {}).get("mode", "whitelist_only")
    total_ctvs = len(db.get("ctvs", {}))
    total_users = len(users_db.get("users", {}))
    mode_text = "🟢 Whitelist Only (Chỉ duyệt mới lên Gold)" if current_mode == "whitelist_only" else "🟣 All Active (Mở tự do toàn bộ)"

    try:
        from kira_token_manager import kira_token_mgr
        active_t = kira_token_mgr.get_active_token()
        all_t = kira_token_mgr.get_all_tokens()
        active_mask = f"{active_t[:8]}...{active_t[-4:]}" if len(active_t) > 12 else (active_t or "Chưa có")
        kira_line = f"🔑 <b>Token Kira AI:</b> <code>{active_mask}</code> ({len(all_t)} key sẵn sàng)\n"
    except Exception:
        kira_line = ""

    text = (
        f"🛠️ <b>BẢNG QUẢN TRỊ ADMIN LOCKET GOLD</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚙️ <b>Chế độ Server:</b> <code>{mode_text}</code>\n"
        f"{kira_line}"
        f"👥 <b>Tổng số CTV:</b> <code>{total_ctvs}</code> người\n"
        f"💎 <b>Tổng số khách trong DB:</b> <code>{total_users}</code> người\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 <i>Bấm chọn các nút bên dưới để quản lý nhanh:</i>"
    )
    keyboard = get_admin_inline_keyboard()
    if hasattr(update_or_query, "callback_query") and update_or_query.callback_query:
        await update_or_query.callback_query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    elif hasattr(update_or_query, "edit_message_text"):
        await update_or_query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    elif hasattr(update_or_query, "message") and update_or_query.message:
        await update_or_query.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

# =====================================================================
# HANDLERS: /start & /help
# =====================================================================

# =====================================================================
# HANDLER: /token (QUẢN LÝ TOKEN KIRA AI 2.5 IMAGE - ADMIN ONLY)
# =====================================================================
async def token_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    if user.id not in db.get("admin_ids", ADMIN_IDS):
        return

    from kira_token_manager import kira_token_mgr

    args = context.args or []
    raw_text = update.message.text.strip() if update.message else ""
    first_arg = args[0].lower() if args else ""

    if first_arg in ["list", "status", "xem"]:
        dash_html = kira_token_mgr.get_dashboard_html()
        kb = get_kira_token_inline_keyboard()
        await update.message.reply_text(dash_html, reply_markup=kb, parse_mode=ParseMode.HTML)
        return

    if first_arg in ["next", "switch", "doi"]:
        new_active = kira_token_mgr.rotate_next_token()
        if new_active:
            new_mask = f"{new_active[:8]}...{new_active[-4:]}" if len(new_active) > 12 else new_active
            await update.message.reply_text(
                f"🔄 <b>ĐÃ CHUYỂN SANG TOKEN KẾ TIẾP!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🎯 <b>Token đang kích hoạt:</b> <code>{new_mask}</code>\n"
                f"🤖 <b>Mô hình:</b> <code>kira-2.5-image</code>",
                parse_mode=ParseMode.HTML
            )
        else:
            await update.message.reply_text("⚠️ Trong kho không có token nào để chuyển đổi!")
        return

    if first_arg in ["test", "check", "kiemtra"]:
        test_msg = await update.message.reply_text("⏳ Đang kiểm tra token Kira AI trực tiếp với mô hình <code>kira-2.5-image</code>...", parse_mode=ParseMode.HTML)
        res = kira_token_mgr.test_token_live()
        status_icon = "✅" if res.get("valid") else "❌"
        await test_msg.edit_text(
            f"{status_icon} <b>KẾT QUẢ KIỂM TRA TOKEN KIRA AI:</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎯 <b>Trạng thái:</b> {res.get('status').upper()}\n"
            f"💬 <b>Chi tiết:</b> {res.get('message')}\n"
            f"🤖 <b>Mô hình:</b> <code>kira-2.5-image</code>",
            parse_mode=ParseMode.HTML
        )
        return

    if first_arg in ["del", "delete", "xoa", "remove"] and len(args) > 1:
        target_token = args[1].strip()
        ok = kira_token_mgr.remove_token(target_token, reason=f"Admin {user.id} xóa thủ công")
        if ok:
            await update.message.reply_text(f"🗑️ Đã xóa token <code>{target_token[:8]}...</code> khỏi kho thành công!", parse_mode=ParseMode.HTML)
        else:
            await update.message.reply_text(f"⚠️ Không tìm thấy token <code>{target_token}</code> trong kho!", parse_mode=ParseMode.HTML)
        return

    if first_arg in ["clear", "xoatatca"]:
        kira_token_mgr.clear_all()
        await update.message.reply_text("🧹 Đã xóa toàn bộ token Kira AI trong kho!", parse_mode=ParseMode.HTML)
        return

    candidate_text = raw_text
    if candidate_text.startswith("/token") or candidate_text.startswith("/kira"):
        candidate_text = re.sub(r"^/(?:token|kira|kiratoken)(?:\s+add)?", "", candidate_text, flags=re.IGNORECASE).strip()

    if candidate_text:
        count, added = kira_token_mgr.add_tokens(candidate_text)
        if count > 0:
            active_t = kira_token_mgr.get_active_token()
            active_mask = f"{active_t[:8]}...{active_t[-4:]}" if len(active_t) > 12 else active_t
            all_t = kira_token_mgr.get_all_tokens()
            kb = get_kira_token_inline_keyboard()
            await update.message.reply_text(
                f"✅ <b>ĐÃ THÊM THÀNH CÔNG {count} TOKEN KIRA AI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🎯 <b>Token đang kích hoạt:</b> <code>{active_mask}</code>\n"
                f"📦 <b>Tổng token trong kho:</b> <b>{len(all_t)}</b> token sẵn sàng\n"
                f"🤖 <b>Mô hình hoạt động:</b> <code>kira-2.5-image</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⚙️ <b>Cơ chế tự động:</b>\n"
                f"Khi token đang dùng hết lượt, server sẽ <b>tự động xóa vĩnh viễn key đó</b> và chuyển sang key kế tiếp để phục vụ Locket liên tục không bị gián đoạn!",
                reply_markup=kb,
                parse_mode=ParseMode.HTML
            )
            return
        else:
            await update.message.reply_text(
                "⚠️ Không tìm thấy token mới hợp lệ (hoặc các token đã có sẵn trong kho)!\n"
                "Cú pháp: <code>/token &lt;key1&gt; &lt;key2&gt; ...</code> (mỗi key bắt đầu bằng kira_...)",
                parse_mode=ParseMode.HTML
            )
            return

    dash_html = kira_token_mgr.get_dashboard_html()
    kb = get_kira_token_inline_keyboard()
    await update.message.reply_text(dash_html, reply_markup=kb, parse_mode=ParseMode.HTML)

async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    # 1. Kích hoạt bàn phím Reply Keyboard cố định dưới ô gõ
    reply_kb = get_main_reply_keyboard(is_admin)
    notice_text = (
        f"📢 <b>HỆ THỐNG ĐÃ KÍCH HOẠT BÀN PHÍM NÚT BẤM!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Nhóm Telegram dành riêng cho CTV & Khách Hàng:</b>\n"
        f"👉 Link nhóm Zalo: <a href=\"{ZALO_GROUP_URL}\">{ZALO_GROUP_URL}</a>\n\n"
        f"<i>(Bạn có thể bấm trực tiếp các nút bấm bên dưới khung chat hoặc trên tin nhắn mà không cần nhớ câu lệnh)</i>"
    )
    await update.message.reply_text(notice_text, reply_markup=reply_kb, parse_mode=ParseMode.HTML)

    # 2. Giao diện bảng chọn Inline đầy đủ chức năng
    user_points = ctv.get("points", 0)
    user_money = user_points * RATE_PER_POINT

    msg = (
        f"👑 <b>HỆ THỐNG LOCKET GOLD & ĐĂNG VIDEO 30S</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👋 Xin chào <b>{user.full_name}</b>!\n"
        f"⭐ <b>Số dư điểm CTV:</b> <code>{user_points:,}</code> điểm (<b>{user_money:,} VNĐ</b>)\n"
        f"💵 <b>Tỷ lệ nạp tiền:</b> <code>1 điểm = 5,000 VNĐ</code>\n\n"
        f"💎 <b>BẢNG GIÁ DỊCH VỤ:</b>\n"
        f"• <b>Gold 1 Tháng:</b> <b>5,000đ</b> (1 điểm) | <b>1 Năm:</b> <b>10,000đ</b> | <b>Vĩnh Viễn:</b> <b>15,000đ</b>\n"
        f"• <b>Đăng Video 30s:</b> <b>2,000đ / lần up</b>\n"
        f"• <b>Đăng Video 60s:</b> <b>5,000đ / lần up</b> <i>(Admin miễn phí 100%)</i>\n\n"
        f"👉 <b>Chọn chức năng bên dưới để thao tác:</b>"
    )
    if is_admin:
        msg += "\n\n👑 <i>(Bạn là Admin: Được đăng video miễn phí & Bấm 'Menu Quản Trị Admin')</i>"

    await update.message.reply_text(msg, reply_markup=get_main_inline_keyboard(is_admin), parse_mode=ParseMode.HTML)


async def nhom_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        f"👥 <b>NHÓM TELEGRAM DÀNH RIÊNG CHO CTV LOCKET</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 <b>Link tham gia:</b> <a href=\"{CTV_GROUP_URL}\">{CTV_GROUP_URL}</a>\n\n"
        f"📌 <b>Quyền lợi khi vào nhóm:</b>\n"
        f"• Nhận thông báo bảo trì, cập nhật mới nhất từ Admin.\n"
        f"• Hỗ trợ kỹ thuật và giải đáp khi khách cài đặt.\n"
        f"• Nhận link và file profile cấu hình mới nhất.\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Bấm nút bên dưới để tham gia ngay:"
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("👉 Vào Nhóm CTV (https://t.me/ctvlocket)", url=CTV_GROUP_URL)],
        [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
    ])
    await update.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

# =====================================================================
# HANDLERS: ĐĂNG NHẬP LOCKET & QUẢN LÝ TÀI KHOẢN
# =====================================================================
async def login_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not context.args or len(context.args) < 2:
        context.user_data["waiting_locket_login"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "🔑 <b>ĐĂNG NHẬP TÀI KHOẢN LOCKET</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "Để đăng video 30s lên Locket, bạn cần đăng nhập tài khoản Locket của bạn trước.\n\n"
            "👉 <b>Vui lòng gửi Email và Mật khẩu Locket theo cú pháp:</b>\n"
            "<code>&lt;email&gt; &lt;mật_khẩu&gt;</code>\n"
            "<i>(Ví dụ: <code>abc@gmail.com 12345678</code>)</i>\n\n"
            "Hoặc gõ nhanh: <code>/login abc@gmail.com 12345678</code>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    email = context.args[0].strip()
    password = context.args[1].strip()
    await do_locket_login(update, context, user, email, password)

async def logout_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if delete_user_session(user.id):
        await update.message.reply_text("✅ <b>Đã đăng xuất tài khoản Locket thành công!</b>", parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text("ℹ️ Bạn chưa đăng nhập tài khoản Locket nào.", parse_mode=ParseMode.HTML)

async def me_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    sess = get_user_session(user.id)
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    if not sess:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔑 Đăng Nhập Locket", callback_data="locket_login_prompt")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "⚠️ <b>Bạn chưa đăng nhập tài khoản Locket!</b>\n"
            "Vui lòng gõ <code>/login &lt;email&gt; &lt;mật_khẩu&gt;</code> để đăng nhập.",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
    credits_60s = sess.get("video_credits_60s", 0)
    c30_text = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{credits_30s} lượt</b>"
    c60_text = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{credits_60s} lượt</b>"

    text = (
        f"👤 <b>THÔNG TIN TÀI KHOẢN LOCKET</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>Email:</b> <code>{sess.get('email')}</code>\n"
        f"🆔 <b>Locket UID:</b> <code>{sess.get('uid')}</code>\n"
        f"📹 <b>Lượt up video 30s (2k):</b> {c30_text}\n"
        f"🎥 <b>Lượt up video 60s (5k):</b> {c60_text}\n"
        f"👑 <b>Quyền hạn:</b> {'👑 Admin' if is_admin else '👤 CTV'}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Gõ <code>/logout</code> nếu bạn muốn đổi sang tài khoản Locket khác.</i>"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📹 Up Video 30s", callback_data="select_up_30s"),
            InlineKeyboardButton("🎥 Up Video 60s", callback_data="select_up_60s")
        ],
        [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
    ])
    await update.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

async def do_locket_login(update: Update, context: ContextTypes.DEFAULT_TYPE, user, email: str, password: str):
    wait_msg = await update.message.reply_text("⏳ <i>Đang xác thực tài khoản Locket...</i>", parse_mode=ParseMode.HTML)
    ok, res, err = login_locket_account(email, password)
    if not ok:
        await wait_msg.edit_text(f"❌ <b>Đăng nhập thất bại:</b> {err}", parse_mode=ParseMode.HTML)
        return

    existing = get_user_session(user.id) or {}
    session = {
        "email": res["email"],
        "uid": res["uid"],
        "id_token": res["id_token"],
        "refresh_token": res["refresh_token"],
        "expires_at": time.time() + res["expires_in"],
        "video_credits": existing.get("video_credits", 0),
        "video_credits_30s": existing.get("video_credits_30s", existing.get("video_credits", 0)),
        "video_credits_60s": existing.get("video_credits_60s", 0),
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_user_session(user.id, session)

    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)
    credits_30s = session.get("video_credits_30s", 0)
    credits_60s = session.get("video_credits_60s", 0)
    c30_text = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{credits_30s} lượt</b>"
    c60_text = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{credits_60s} lượt</b>"

    await wait_msg.edit_text(
        f"✅ <b>ĐĂNG NHẬP LOCKET THÀNH CÔNG!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>Email:</b> <code>{res['email']}</code>\n"
        f"🆔 <b>Locket UID:</b> <code>{res['uid']}</code>\n"
        f"📹 <b>Lượt up video 30s:</b> {c30_text}\n"
        f"🎥 <b>Lượt up video 60s:</b> {c60_text}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 Bây giờ bạn có thể gửi video (30s hoặc 60s) trực tiếp cho bot để đăng lên Locket!",
        reply_markup=get_main_inline_keyboard(is_admin),
        parse_mode=ParseMode.HTML
    )

# =====================================================================
# HANDLERS: ĐĂNG VIDEO (30S / 60S) & QUÉT QR CHO CTV / USER
# =====================================================================
async def up_video_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    sess = get_user_session(user.id)
    if not sess:
        context.user_data["waiting_locket_login"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔑 Đăng Nhập Locket Ngay", callback_data="locket_login_prompt")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        msg = (
            "⚠️ <b>BẠN CHƯA ĐĂNG NHẬP TÀI KHOẢN LOCKET!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "Để sử dụng tính năng đăng video (30s / 60s), bạn bắt buộc phải đăng nhập tài khoản Locket trước.\n\n"
            "👉 Hãy gõ: <code>/login &lt;email&gt; &lt;mật_khẩu&gt;</code>\n"
            "Hoặc bấm nút <b>🔑 Đăng Nhập Locket Ngay</b> bên dưới!"
        )
        if update.callback_query:
            await update.callback_query.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)
        else:
            await update.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)
        return

    credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
    credits_60s = sess.get("video_credits_60s", 0)
    c30_str = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{credits_30s} lượt</b>"
    c60_str = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{credits_60s} lượt</b>"

    context.user_data["waiting_upload_video"] = True

    msg = (
        f"🎬 <b>CHẾ ĐỘ ĐĂNG VIDEO LÊN LOCKET</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Tài khoản Locket:</b> <code>{sess.get('email')}</code>\n"
        f"📹 <b>Lượt up video 30s (2,000đ):</b> {c30_str}\n"
        f"🎥 <b>Lượt up video 60s (5,000đ):</b> {c60_str}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👉 <b>Bạn có thể gửi VIDEO ngay bây giờ!</b>\n"
        f"<i>Bot sẽ tự động nhận diện theo độ dài video:</i>\n"
        f"• Video ≤ 30s: Tự trừ 1 lượt 30s (2k)\n"
        f"• Video 31s - 60s: Tự trừ 1 lượt 60s (5k)\n\n"
        f"<i>Hoặc chọn nạp lượt / chọn gói cụ thể bên dưới:</i>"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📹 Gửi Video 30s", callback_data="select_up_30s"),
            InlineKeyboardButton("🎥 Gửi Video 60s", callback_data="select_up_60s")
        ],
        [
            InlineKeyboardButton("💳 Nạp Lượt 30s (2,000đ)", callback_data="buy_video_30s"),
            InlineKeyboardButton("💳 Nạp Lượt 60s (5,000đ)", callback_data="buy_video_60s")
        ],
        [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
    ])
    if update.callback_query:
        await update.callback_query.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)

async def select_up_pkg_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, pkg: str):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)
    sess = get_user_session(user.id)
    if not sess:
        await up_video_handler(update, context)
        return

    credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
    credits_60s = sess.get("video_credits_60s", 0)
    cur_credit = credits_30s if pkg == "30s" else credits_60s
    pkg_name = "Video 30s" if pkg == "30s" else "Video 60s"
    pkg_max = "30 giây" if pkg == "30s" else "60 giây"
    pkg_price = "2,000đ" if pkg == "30s" else "5,000đ"

    if is_admin or cur_credit > 0:
        context.user_data["waiting_upload_video"] = True
        context.user_data["selected_video_pkg"] = pkg
        c_text = "<b>Vô hạn (Admin)</b>" if is_admin else f"<b>{cur_credit} lượt</b>"
        msg = (
            f"🎬 <b>CHẾ ĐỘ ĐĂNG {pkg_name.upper()} LÊN LOCKET</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Tài khoản Locket:</b> <code>{sess.get('email')}</code>\n"
            f"⭐ <b>Số dư lượt {pkg}:</b> {c_text}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👉 <b>Hãy gửi VIDEO (tối đa {pkg_max})</b> bạn muốn đăng lên Locket ngay bây giờ!\n"
            f"<i>(Bạn có thể viết kèm Chú thích / Caption nếu muốn)</i>"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")]
        ])
        if update.callback_query:
            await update.callback_query.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)
        else:
            await update.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    else:
        await create_video_order(update, context, user, sess, pkg=pkg)

async def create_video_order(update: Update, context: ContextTypes.DEFAULT_TYPE, user, sess: dict, pkg: str = "30s"):
    order_id = f"VU{random.randint(100000, 999999)}"
    amount = 2000 if pkg == "30s" else 5000
    transfer_content = f"UP{pkg.upper()} {order_id}"
    pkg_name = "Video 30s" if pkg == "30s" else "Video 60s"

    db = load_ctv_db()
    db.setdefault("video_orders", {})[order_id] = {
        "order_id": order_id,
        "pkg": pkg,
        "user_id": user.id,
        "user_name": user.full_name,
        "user_username": user.username or "",
        "email": sess.get("email", ""),
        "amount": amount,
        "status": "pending",
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_ctv_db(db)

    qr_url = generate_vietqr_url(amount, transfer_content)

    user_caption = (
        f"💳 <b>THANH TOÁN 1 LƯỢT ĐĂNG {pkg_name.upper()}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Tài khoản Locket:</b> <code>{sess.get('email')}</code>\n"
        f"💰 <b>Giá:</b> <b>{amount:,} VNĐ / 1 lượt đăng</b>\n"
        f"🏦 <b>Ngân hàng:</b> <b>MB Bank</b>\n"
        f"🔢 <b>Số tài khoản:</b> <code>{BANK_ACCOUNT}</code>\n"
        f"👤 <b>Chủ tài khoản:</b> <b>{BANK_HOLDER}</b>\n"
        f"📝 <b>Nội dung CK:</b> <code>{transfer_content}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>HƯỚNG DẪN:</b>\n"
        f"1️⃣ Quét mã QR trên bằng app ngân hàng để chuyển đúng <b>{amount:,}đ</b>.\n"
        f"2️⃣ Sau khi chuyển, Admin sẽ nhận thông báo và bấm Duyệt ngay.\n"
        f"3️⃣ Bạn sẽ nhận được thông báo để gửi video {pkg} đăng lên Locket!\n\n"
        f"<i>(Mã đơn: <code>#{order_id}</code>)</i>"
    )
    user_keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
    ])

    if update.callback_query:
        await update.callback_query.message.reply_photo(photo=qr_url, caption=user_caption, reply_markup=user_keyboard, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_photo(photo=qr_url, caption=user_caption, reply_markup=user_keyboard, parse_mode=ParseMode.HTML)

    # Gửi thông báo cho Admin
    admin_buttons = [
        [
            InlineKeyboardButton(f"✅ Duyệt (+1 Lượt {pkg})", callback_data=f"adm_appuv_{order_id}"),
            InlineKeyboardButton("❌ Từ Chối", callback_data=f"adm_rejuv_{order_id}")
        ]
    ]
    admin_text = (
        f"🔔 <b>YÊU CẦU MUA LƯỢT ĐĂNG {pkg_name.upper()} ({amount:,}đ)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Người dùng:</b> {user.full_name} (ID: <code>{user.id}</code>)\n"
        f"📧 <b>Locket Email:</b> <code>{sess.get('email')}</code>\n"
        f"📦 <b>Gói video:</b> <b>{pkg_name}</b>\n"
        f"💰 <b>Số tiền:</b> <b>{amount:,} VNĐ</b> (+1 lượt {pkg})\n"
        f"📝 <b>Nội dung CK:</b> <code>{transfer_content}</code>\n"
        f"⏰ <b>Thời gian:</b> {datetime.datetime.now().strftime('%H:%M:%S %d/%m/%Y')}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Vui lòng kiểm tra biến động số dư MB Bank rồi bấm nút bên dưới:"
    )

    for admin_id in db.get("admin_ids", ADMIN_IDS):
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=admin_text,
                reply_markup=InlineKeyboardMarkup(admin_buttons),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Không thể gửi tin nhắn cho Admin {admin_id}: {e}")

async def admin_video_topup_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_user = query.from_user
    data = query.data

    db = load_ctv_db()
    if admin_user.id not in db.get("admin_ids", ADMIN_IDS):
        await query.message.reply_text("🚫 Bạn không phải là Admin!")
        return

    action = "approve" if data.startswith("adm_appuv_") else "reject"
    order_id = data.replace("adm_appuv_", "").replace("adm_rejuv_", "")

    order = db.get("video_orders", {}).get(order_id)
    if not order:
        await query.edit_message_text(f"⚠️ Đơn video <code>#{order_id}</code> không tồn tại hoặc đã bị xóa!", parse_mode=ParseMode.HTML)
        return

    if order.get("status") != "pending":
        await query.edit_message_text(
            f"⚠️ Đơn <code>#{order_id}</code> đã được xử lý trước đó ({order.get('status')})!",
            parse_mode=ParseMode.HTML
        )
        return

    buyer_id = order["user_id"]
    amount = order["amount"]
    pkg = order.get("pkg", "30s")
    pkg_name = "Video 30s" if pkg == "30s" else "Video 60s"

    if action == "approve":
        order["status"] = "approved"
        order["approved_by"] = admin_user.id
        order["approved_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_ctv_db(db)

        # Cộng lượt vào session của user
        sess = get_user_session(buyer_id) or {}
        if pkg == "30s":
            cur_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
            sess["video_credits_30s"] = cur_30s + 1
            sess["video_credits"] = sess["video_credits_30s"]
            new_credits = sess["video_credits_30s"]
        else:
            sess["video_credits_60s"] = sess.get("video_credits_60s", 0) + 1
            new_credits = sess["video_credits_60s"]
        save_user_session(buyer_id, sess)

        # Cập nhật tin nhắn Admin
        await query.edit_message_text(
            f"✅ <b>ĐÃ DUYỆT ĐƠN UP {pkg_name.upper()} #{order_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 Người dùng: {order['user_name']} (ID: <code>{buyer_id}</code>)\n"
            f"💰 Số tiền: <b>{amount:,} VNĐ</b>\n"
            f"🎬 Lượt up: <b>+1 lượt {pkg}</b> (Hiện có: {new_credits} lượt {pkg})\n"
            f"👮 Người duyệt: <b>{admin_user.full_name}</b> lúc {datetime.datetime.now().strftime('%H:%M:%S %d/%m')}",
            parse_mode=ParseMode.HTML
        )

        # Báo tin cho người mua
        try:
            await context.bot.send_message(
                chat_id=int(buyer_id),
                text=(
                    f"🎉 <b>THANH TOÁN THÀNH CÔNG!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Đơn thanh toán <b>#{order_id}</b> ({amount:,}đ) đã được Admin phê duyệt!\n"
                    f"⭐ <b>Bạn nhận được:</b> <b>+1 lượt đăng {pkg_name}</b>\n"
                    f"🎬 <b>Số dư lượt {pkg}:</b> <code>{new_credits} lượt</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👉 <b>Bây giờ hãy gửi VIDEO ({pkg})</b> lên bot để đăng ngay nhé!"
                ),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Không thể gửi thông báo duyệt video cho user {buyer_id}: {e}")

    else:
        order["status"] = "rejected"
        order["rejected_by"] = admin_user.id
        order["rejected_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_ctv_db(db)

        await query.edit_message_text(
            f"❌ <b>ĐÃ TỪ CHỐI ĐƠN UP {pkg_name.upper()} #{order_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 Người dùng: {order['user_name']} (ID: <code>{buyer_id}</code>)\n"
            f"💰 Số tiền: {amount:,} VNĐ\n"
            f"👮 Từ chối bởi: <b>{admin_user.full_name}</b>",
            parse_mode=ParseMode.HTML
        )

        try:
            await context.bot.send_message(
                chat_id=int(buyer_id),
                text=f"⚠️ <b>Đơn thanh toán #{order_id} ({amount:,}đ) của bạn đã bị từ chối!</b>\nVui lòng kiểm tra lại giao dịch chuyển khoản hoặc liên hệ Admin.",
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Không thể gửi thông báo từ chối cho user {buyer_id}: {e}")

async def send_ai_filter_menu(target_obj, context: ContextTypes.DEFAULT_TYPE, user, edit: bool = False):
    sess = get_user_session(user.id)
    credit_line = ""
    if sess and sess.get("uid"):
        cur_ai = get_ai_credits(sess["uid"])
        credit_line = (
            f"📱 <b>Nick đang kết nối:</b> <code>{sess.get('email', sess['uid'])}</code>\n"
            f"🎟️ <b>Lượt Filter AI còn lại:</b> <code>{cur_ai} lượt</code>\n\n"
        )
    text = (
        f"✨ <b>MUA LƯỢT DÙNG FILTER AI LOCKET</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{credit_line}"
        f"🎨 <i>Khung viền & Photobooth dùng miễn phí không giới hạn.\n"
        f"Các hiệu ứng AI (tạo ảnh AI / Sticker AI) dùng theo lượt:</i>\n\n"
        f"🎁 <b>BẢNG GIÁ LƯỢT FILTER AI:</b>\n"
        f"• <b>5,000 VNĐ</b> ➔ <b>7 lượt AI</b>\n"
        f"• <b>10,000 VNĐ</b> ➔ <b>15 lượt AI</b>\n"
        f"• <b>30,000 VNĐ</b> ➔ <b>50 lượt AI</b>\n\n"
        f"👉 <b>Chọn gói lượt AI bạn muốn mua bên dưới:</b>"
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✨ 7 Lượt AI — 5.000đ", callback_data="select_aipkg_ai_7")],
        [InlineKeyboardButton("🔥 15 Lượt AI — 10.000đ", callback_data="select_aipkg_ai_15")],
        [InlineKeyboardButton("💎 50 Lượt AI — 30.000đ", callback_data="select_aipkg_ai_50")],
        [InlineKeyboardButton("🔍 Kiểm Tra Số Lượt AI", callback_data="check_ai_credits_prompt")],
        [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")],
    ])
    if edit:
        try:
            await target_obj.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
            return
        except Exception:
            pass
    msg_target = target_obj.message if hasattr(target_obj, "message") and target_obj.message else target_obj
    await msg_target.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

async def ai_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_waiting_states(context)
    user = update.effective_user
    get_or_create_ctv(user.id, user.full_name, user.username or "")
    await send_ai_filter_menu(update.message, context, user, edit=False)

async def create_ai_filter_order(reply_target, context: ContextTypes.DEFAULT_TYPE, user, raw_target: str, pkg_key: str):
    pkg = AI_FILTER_PACKAGES.get(pkg_key)
    if not pkg:
        return

    wait_msg = await reply_target.reply_text(
        f"🔍 Đang kiểm tra tài khoản Locket <code>{raw_target}</code>...",
        parse_mode=ParseMode.HTML,
    )
    uid, avatar, clean_username = resolve_locket_username(raw_target)
    if not uid:
        await wait_msg.edit_text(
            f"❌ Không tìm thấy tài khoản Locket <code>{raw_target}</code>!\n"
            f"👉 Vui lòng nhập đúng <b>Username Locket</b>, <b>Link locket.cam/...</b> hoặc <b>UID 28 ký tự</b>.",
            parse_mode=ParseMode.HTML,
        )
        return

    cur_credits = get_ai_credits(uid)
    order_id = f"AI{random.randint(100000, 999999)}"
    amount = pkg["amount"]
    credits = pkg["credits"]
    transfer_content = f"AIFILTER {order_id}"

    db = load_ctv_db()
    db.setdefault("ai_filter_orders", {})[order_id] = {
        "order_id": order_id,
        "pkg_key": pkg_key,
        "pkg_name": pkg["name"],
        "credits": credits,
        "amount": amount,
        "user_id": user.id,
        "user_name": user.full_name,
        "user_username": user.username or "",
        "target_uid": uid,
        "target_name": clean_username,
        "status": "pending",
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    save_ctv_db(db)

    try:
        await wait_msg.delete()
    except Exception:
        pass

    qr_bytes = get_vietqr_photo_bytes(amount, transfer_content)
    user_caption = (
        f"✨ <b>THANH TOÁN MUA LƯỢT FILTER AI</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Gói:</b> <b>{pkg['name']}</b> (<b>+{credits} lượt AI</b>)\n"
        f"👤 <b>Tài khoản Locket:</b> <code>@{clean_username}</code>\n"
        f"🆔 <b>UID:</b> <code>{uid}</code>\n"
        f"🎟️ <b>Lượt AI hiện có:</b> <code>{cur_credits} lượt</code>\n"
        f"💰 <b>Số tiền:</b> <b>{amount:,} VNĐ</b>\n"
        f"🏦 <b>Ngân hàng:</b> <b>MB Bank</b>\n"
        f"🔢 <b>Số tài khoản:</b> <code>{BANK_ACCOUNT}</code>\n"
        f"👤 <b>Chủ tài khoản:</b> <b>{BANK_HOLDER}</b>\n"
        f"📝 <b>Nội dung CK:</b> <code>{transfer_content}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>HƯỚNG DẪN:</b>\n"
        f"1️⃣ Quét mã QR trên bằng app ngân hàng để chuyển đúng <b>{amount:,}đ</b>.\n"
        f"2️⃣ Admin kiểm tra tiền vào sẽ bấm duyệt cộng ngay <b>+{credits} lượt AI</b>.\n"
        f"3️⃣ Xong là dùng ngay Filter AI trong Locket!\n\n"
        f"<i>(Mã đơn: <code>#{order_id}</code>)</i>"
    )
    user_buttons = []
    ctv_info = db.get("ctvs", {}).get(str(user.id), {})
    ctv_points = int(ctv_info.get("points", 0) or 0)
    if ctv_points >= amount:
        user_buttons.append([
            InlineKeyboardButton(f"⭐ Dùng Điểm CTV (-{amount:,} điểm)", callback_data=f"ai_pay_points_{order_id}")
        ])
    user_buttons.append([InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")])
    user_keyboard = InlineKeyboardMarkup(user_buttons)

    sent_photo = False
    if qr_bytes:
        try:
            await reply_target.reply_photo(photo=io.BytesIO(qr_bytes), caption=user_caption, reply_markup=user_keyboard, parse_mode=ParseMode.HTML)
            sent_photo = True
        except Exception as e:
            logger.error(f"Lỗi gửi QR AI filter: {e}")
    if not sent_photo:
        qr_url = generate_vietqr_url(amount, transfer_content)
        try:
            await reply_target.reply_photo(photo=qr_url, caption=user_caption, reply_markup=user_keyboard, parse_mode=ParseMode.HTML)
        except Exception:
            await reply_target.reply_text(user_caption, reply_markup=user_keyboard, parse_mode=ParseMode.HTML)

    admin_buttons = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"✅ Duyệt (+{credits} Lượt AI)", callback_data=f"adm_appai_{order_id}"),
            InlineKeyboardButton("❌ Từ Chối", callback_data=f"adm_rejai_{order_id}"),
        ]
    ])
    admin_text = (
        f"🔔 <b>YÊU CẦU MUA LƯỢT FILTER AI ({amount:,}đ)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Người mua:</b> {user.full_name} (ID: <code>{user.id}</code>)\n"
        f"🎯 <b>Nick Locket nhận lượt:</b> <code>@{clean_username}</code>\n"
        f"🆔 <b>UID:</b> <code>{uid}</code>\n"
        f"📦 <b>Gói:</b> <b>{pkg['name']}</b> (<b>+{credits} lượt AI</b>)\n"
        f"💰 <b>Số tiền:</b> <b>{amount:,} VNĐ</b>\n"
        f"📝 <b>Nội dung CK:</b> <code>{transfer_content}</code>\n"
        f"⏰ <b>Thời gian:</b> {datetime.datetime.now().strftime('%H:%M:%S %d/%m/%Y')}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Kiểm tra biến động số dư MB Bank rồi bấm Duyệt bên dưới:"
    )
    for admin_id in db.get("admin_ids", ADMIN_IDS):
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=admin_text,
                reply_markup=admin_buttons,
                parse_mode=ParseMode.HTML,
            )
        except Exception as e:
            logger.error(f"Không thể gửi đơn AI cho Admin {admin_id}: {e}")

async def ai_filter_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user = query.from_user
    get_or_create_ctv(user.id, user.full_name, user.username or "")

    if data == "ai_filter_menu":
        clear_waiting_states(context)
        await send_ai_filter_menu(query, context, user, edit=True)
        return

    if data.startswith("select_aipkg_"):
        pkg_key = data[len("select_aipkg_"):]
        pkg = AI_FILTER_PACKAGES.get(pkg_key)
        if not pkg:
            return
        clear_waiting_states(context)
        context.user_data["waiting_ai_target"] = pkg_key
        buttons = []
        sess = get_user_session(user.id)
        if sess and sess.get("uid"):
            buttons.append([
                InlineKeyboardButton(
                    f"📱 Dùng nick đang login ({sess.get('email', sess['uid'])})",
                    callback_data=f"ai_use_self_{pkg_key}",
                )
            ])
        buttons.append([InlineKeyboardButton("🔄 Chọn Gói AI Khác", callback_data="ai_filter_menu")])
        buttons.append([InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")])
        buttons.append([InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")])
        text = (
            f"✨ <b>CHỌN GÓI: {pkg['name'].upper()}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎁 <b>Số lượt nhận:</b> <b>+{pkg['credits']} lượt AI</b>\n"
            f"💰 <b>Giá:</b> <b>{pkg['amount']:,} VNĐ</b>\n\n"
            f"👉 <b>Vui lòng gửi Username Locket, Link locket.cam/... hoặc UID Locket cần cộng lượt:</b>\n"
            f"<i>(Ví dụ: <code>phong200614</code> hoặc <code>https://locket.cam/phong200614</code>)</i>"
        )
        try:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)
        except Exception:
            await query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)
        return

    if data.startswith("ai_use_self_"):
        pkg_key = data[len("ai_use_self_"):]
        sess = get_user_session(user.id)
        clear_waiting_states(context)
        if not sess or not sess.get("uid"):
            await query.message.reply_text("⚠️ Bạn chưa đăng nhập Locket! Hãy gửi Username/Link Locket hoặc dùng `/login`.")
            return
        await create_ai_filter_order(query.message, context, user, sess["uid"], pkg_key)
        return

    if data == "check_ai_credits_prompt":
        clear_waiting_states(context)
        sess = get_user_session(user.id)
        if sess and sess.get("uid"):
            cur_ai = get_ai_credits(sess["uid"])
            await query.message.reply_text(
                f"🎟️ <b>LƯỢT FILTER AI HIỆN TẠI</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📱 <b>Tài khoản:</b> <code>{sess.get('email', sess['uid'])}</code>\n"
                f"🆔 <b>UID:</b> <code>{sess['uid']}</code>\n"
                f"✨ <b>Số lượt AI còn lại:</b> <b>{cur_ai} lượt</b>\n\n"
                f"<i>Muốn kiểm tra nick khác, hãy gửi Username/Link Locket hoặc gõ <code>/checkai &lt;username&gt;</code>.</i>",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("✨ Mua Thêm Lượt AI", callback_data="ai_filter_menu")],
                    [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")],
                ]),
                parse_mode=ParseMode.HTML,
            )
            context.user_data["waiting_check_ai_uid"] = True
            return
        context.user_data["waiting_check_ai_uid"] = True
        await query.message.reply_text(
            "🔍 <b>KIỂM TRA LƯỢT FILTER AI</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 Vui lòng gửi <b>Username, Link hoặc UID Locket</b> bạn muốn kiểm tra:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
                [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")],
            ]),
            parse_mode=ParseMode.HTML,
        )

async def admin_ai_order_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_user = query.from_user
    data = query.data

    db = load_ctv_db()
    if admin_user.id not in db.get("admin_ids", ADMIN_IDS):
        await query.message.reply_text("🚫 Bạn không phải là Admin!")
        return

    action = "approve" if data.startswith("adm_appai_") else "reject"
    order_id = data.replace("adm_appai_", "").replace("adm_rejai_", "")
    order = db.get("ai_filter_orders", {}).get(order_id)
    if not order:
        await query.edit_message_text(f"⚠️ Đơn lượt AI <code>#{order_id}</code> không tồn tại!", parse_mode=ParseMode.HTML)
        return
    if order.get("status") != "pending":
        await query.edit_message_text(
            f"⚠️ Đơn lượt AI <code>#{order_id}</code> đã xử lý trước đó ({order.get('status')})!",
            parse_mode=ParseMode.HTML,
        )
        return

    buyer_id = order["user_id"]
    amount = int(order["amount"])
    credits = int(order["credits"])
    target_uid = order["target_uid"]
    target_name = order.get("target_name") or target_uid
    pkg_name = order.get("pkg_name") or f"Gói {credits} Lượt AI"

    if action == "approve":
        order["status"] = "approved"
        order["approved_by"] = admin_user.id
        order["approved_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_ctv_db(db)

        new_credits, _ = add_ai_credits(
            target_uid,
            credits,
            name=target_name,
            note=f"Mua {pkg_name} (#{order_id})",
        )
        sync_ai_credits_to_server(target_uid, credits, name=target_name, note=f"Đơn #{order_id}")

        await query.edit_message_text(
            f"✅ <b>ĐÃ DUYỆT ĐƠN FILTER AI #{order_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Người mua:</b> {order['user_name']} (ID: <code>{buyer_id}</code>)\n"
            f"🎯 <b>Nick Locket:</b> <code>@{target_name}</code> (<code>{target_uid}</code>)\n"
            f"💰 <b>Số tiền:</b> <b>{amount:,} VNĐ</b>\n"
            f"✨ <b>Đã cộng:</b> <b>+{credits} lượt AI</b> (Hiện có: <b>{new_credits} lượt</b>)\n"
            f"👮 <b>Duyệt bởi:</b> {admin_user.full_name} lúc {datetime.datetime.now().strftime('%H:%M:%S %d/%m')}",
            parse_mode=ParseMode.HTML,
        )

        try:
            await context.bot.send_message(
                chat_id=int(buyer_id),
                text=(
                    f"🎉 <b>MUA LƯỢT FILTER AI THÀNH CÔNG!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Đơn <b>#{order_id}</b> ({amount:,}đ) đã được Admin duyệt!\n"
                    f"🎯 <b>Tài khoản Locket:</b> <code>@{target_name}</code>\n"
                    f"✨ <b>Bạn nhận được:</b> <b>+{credits} lượt dùng Filter AI</b>\n"
                    f"🎟️ <b>Số lượt AI hiện có:</b> <code>{new_credits} lượt</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👉 Mở app Locket và sử dụng Filter AI ngay nhé!"
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception as e:
            logger.error(f"Không thể báo duyệt AI cho buyer {buyer_id}: {e}")
    else:
        order["status"] = "rejected"
        order["rejected_by"] = admin_user.id
        order["rejected_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_ctv_db(db)

        await query.edit_message_text(
            f"❌ <b>ĐÃ TỪ CHỐI ĐƠN FILTER AI #{order_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 Người mua: {order['user_name']} (ID: <code>{buyer_id}</code>)\n"
            f"🎯 Nick Locket: <code>@{target_name}</code>\n"
            f"💰 Số tiền: {amount:,} VNĐ\n"
            f"👮 Từ chối bởi: <b>{admin_user.full_name}</b>",
            parse_mode=ParseMode.HTML,
        )
        try:
            await context.bot.send_message(
                chat_id=int(buyer_id),
                text=f"⚠️ <b>Đơn mua lượt Filter AI #{order_id} ({amount:,}đ) đã bị từ chối!</b>\nVui lòng kiểm tra lại chuyển khoản hoặc liên hệ Admin.",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass

async def ctv_ai_pay_points_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user = query.from_user
    if not data.startswith("ai_pay_points_"):
        return
    order_id = data[len("ai_pay_points_"):]
    db = load_ctv_db()
    order = db.get("ai_filter_orders", {}).get(order_id)
    if not order:
        await query.message.reply_text(f"⚠️ Đơn <code>#{order_id}</code> không tồn tại!", parse_mode=ParseMode.HTML)
        return
    if order.get("status") != "pending":
        await query.message.reply_text(f"⚠️ Đơn <code>#{order_id}</code> đã được xử lý trước đó!", parse_mode=ParseMode.HTML)
        return
    if order["user_id"] != user.id:
        await query.message.reply_text("🚫 Bạn không thể thanh toán đơn hàng của người khác!")
        return

    amount = int(order["amount"])
    credits = int(order["credits"])
    target_uid = order["target_uid"]
    target_name = order.get("target_name") or target_uid
    pkg_name = order.get("pkg_name") or f"Gói {credits} Lượt AI"

    ctv_info = db.get("ctvs", {}).get(str(user.id))
    cur_points = int(ctv_info.get("points", 0) if ctv_info else 0)
    if not ctv_info or cur_points < amount:
        await query.message.reply_text(
            f"❌ <b>Số dư điểm CTV không đủ!</b>\n"
            f"Bạn cần <b>{amount:,} điểm</b> nhưng số dư hiện tại chỉ có <b>{cur_points:,} điểm</b>.",
            parse_mode=ParseMode.HTML
        )
        return

    # Trừ điểm CTV
    ctv_info["points"] = cur_points - amount
    order["status"] = "paid_with_points"
    order["paid_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_ctv_db(db)

    # Cộng lượt AI cho target_uid
    new_credits, _ = add_ai_credits(target_uid, credits, name=target_name, note=f"CTV {user.full_name} đổi {amount} điểm")
    sync_ai_credits_to_server(target_uid, credits, name=target_name, note=f"CTV đổi điểm #{order_id}")

    success_text = (
        f"🎉 <b>ĐỔI ĐIỂM CTV LẤY LƯỢT AI THÀNH CÔNG!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Khách hàng:</b> <code>@{target_name}</code>\n"
        f"🆔 <b>UID:</b> <code>{target_uid}</code>\n"
        f"📦 <b>Gói:</b> <b>{pkg_name}</b> (<b>+{credits} lượt AI</b>)\n"
        f"💰 <b>Điểm đã trừ:</b> <code>-{amount:,} điểm</code>\n"
        f"⭐ <b>Số dư điểm còn lại:</b> <code>{ctv_info['points']:,} điểm</code>\n"
        f"🎟️ <b>Tổng lượt AI hiện có:</b> <b>{new_credits} lượt</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📲 <i>Khách hàng đã có thể mở app Locket và dùng ngay Filter AI!</i>"
    )
    try:
        await query.edit_message_caption(
            caption=success_text,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
            ]),
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        await query.message.reply_text(
            success_text,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
            ]),
            parse_mode=ParseMode.HTML,
        )

async def check_ai_credits_for_target(reply_target, raw_target: str):
    uid, _, clean_username = resolve_locket_username(raw_target)
    if not uid:
        await reply_target.reply_text(
            f"❌ Không tìm thấy tài khoản Locket <code>{raw_target}</code>!",
            parse_mode=ParseMode.HTML,
        )
        return
    cur_ai = get_ai_credits(uid)
    await reply_target.reply_text(
        f"🎟️ <b>THÔNG TIN LƯỢT FILTER AI</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Tài khoản:</b> <code>@{clean_username}</code>\n"
        f"🆔 <b>UID:</b> <code>{uid}</code>\n"
        f"✨ <b>Số lượt AI còn lại:</b> <b>{cur_ai} lượt</b>",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("✨ Mua Thêm Lượt AI", callback_data="ai_filter_menu")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")],
        ]),
        parse_mode=ParseMode.HTML,
    )

async def checkai_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if context.args:
        await check_ai_credits_for_target(update.message, " ".join(context.args).strip())
        return
    sess = get_user_session(user.id)
    if sess and sess.get("uid"):
        cur_ai = get_ai_credits(sess["uid"])
        await update.message.reply_text(
            f"🎟️ <b>LƯỢT FILTER AI CỦA BẠN:</b> <b>{cur_ai} lượt</b>\n"
            f"🆔 UID: <code>{sess['uid']}</code>",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✨ Mua Thêm Lượt AI", callback_data="ai_filter_menu")],
                [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")],
            ]),
            parse_mode=ParseMode.HTML,
        )
    else:
        context.user_data["waiting_check_ai_uid"] = True
        await update.message.reply_text(
            "👉 Gửi Username / Link / UID Locket để kiểm tra lượt Filter AI (ví dụ: <code>/checkai phong200614</code>):",
            parse_mode=ParseMode.HTML,
        )

async def congluot_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    is_admin = user.id in db.get("admin_ids", ADMIN_IDS)
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    if not is_admin and not ctv.get("is_active"):
        await update.message.reply_text("🚫 Bạn không có quyền sử dụng lệnh này!")
        return

    if len(context.args) < 2:
        guide_text = (
            "🎟️ <b>CÚ PHÁP CỘNG LƯỢT FILTER AI:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <code>/congluot &lt;username/link/uid&gt; &lt;số_lượt&gt;</code>\n"
            "<i>(Hoặc dùng <code>/addai</code> hoặc <code>/tangluot</code>)</i>\n\n"
            "💡 <b>Ví dụ:</b>\n"
            "• <code>/congluot phong200614 15</code>\n"
            "• <code>/congluot phong200614 50</code>\n"
            "• <code>/checkai phong200614</code>"
        )
        await update.message.reply_text(guide_text, parse_mode=ParseMode.HTML)
        return

    raw_target = context.args[0]
    try:
        delta = int(context.args[1])
    except ValueError:
        await update.message.reply_text("⚠️ Số lượt phải là số nguyên (ví dụ: 7, 15, 50 hoặc -5)!")
        return

    uid, _, clean_username = resolve_locket_username(raw_target)
    if not uid:
        await update.message.reply_text(f"❌ Không tìm thấy tài khoản Locket <code>{raw_target}</code>!", parse_mode=ParseMode.HTML)
        return

    if is_admin:
        new_credits, _ = add_ai_credits(uid, delta, name=clean_username, note=f"Admin {user.full_name} điều chỉnh {delta:+d} lượt")
        sync_ai_credits_to_server(uid, delta, name=clean_username, note=f"Admin {user.full_name}")
        await update.message.reply_text(
            f"✅ <b>ADMIN ĐÃ CẬP NHẬT {delta:+d} LƯỢT FILTER AI</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 Tài khoản: <code>@{clean_username}</code>\n"
            f"🆔 UID: <code>{uid}</code>\n"
            f"🎟️ Tổng lượt AI hiện có: <b>{new_credits} lượt</b>.",
            parse_mode=ParseMode.HTML,
        )
    else:
        # CTV dùng điểm để cộng lượt cho khách
        cost_points = 5000 if delta <= 7 else (10000 if delta <= 15 else (30000 if delta <= 50 else delta * 600))
        cur_points = int(ctv.get("points", 0) or 0)
        if cur_points < cost_points:
            await update.message.reply_text(
                f"❌ <b>Số dư điểm CTV không đủ!</b>\n"
                f"Để cấp <b>{delta} lượt AI</b>, bạn cần <b>{cost_points:,} điểm</b> (số dư hiện tại: <b>{cur_points:,} điểm</b>).\n"
                f"👉 Hãy nạp thêm điểm qua lệnh <code>/nap</code> hoặc bấm Menu Nạp Tiền.",
                parse_mode=ParseMode.HTML
            )
            return
        ctv["points"] = cur_points - cost_points
        save_ctv_db(db)
        new_credits, _ = add_ai_credits(uid, delta, name=clean_username, note=f"CTV {user.full_name} đổi {cost_points} điểm lấy {delta} lượt")
        sync_ai_credits_to_server(uid, delta, name=clean_username, note=f"CTV {user.full_name}")
        await update.message.reply_text(
            f"🎉 <b>CTV ĐÃ CỘNG THÀNH CÔNG {delta} LƯỢT FILTER AI</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 Khách hàng: <code>@{clean_username}</code>\n"
            f"🆔 UID: <code>{uid}</code>\n"
            f"💰 Điểm CTV đã trừ: <code>-{cost_points:,} điểm</code>\n"
            f"⭐ Số dư điểm còn lại: <code>{ctv['points']:,} điểm</code>\n"
            f"🎟️ Tổng lượt AI của khách: <b>{new_credits} lượt</b>.",
            parse_mode=ParseMode.HTML,
        )

# =====================================================================
# HANDLER: TIẾP NHẬN VIDEO VÀ UPLOAD LÊN LOCKET (TỐI ĐA 30S)
# =====================================================================
async def video_received_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    # 1. Kiểm tra đăng nhập tài khoản Locket
    sess = get_user_session(user.id)
    if not sess:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔑 Đăng Nhập Locket", callback_data="locket_login_prompt")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "⚠️ <b>Bạn chưa đăng nhập tài khoản Locket!</b>\n\n"
            "Để đăng video 30s lên Locket, bạn bắt buộc phải đăng nhập trước:\n"
            "👉 Bấm nút <b>🔑 Đăng Nhập Locket</b> bên dưới hoặc gõ:\n"
            "<code>/login &lt;email&gt; &lt;mật_khẩu&gt;</code>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    # 2. Kiểm tra quyền & lượt tải video sơ bộ
    credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
    credits_60s = sess.get("video_credits_60s", 0)
    if not is_admin and credits_30s <= 0 and credits_60s <= 0:
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("💳 Nạp Lượt 30s (2,000đ)", callback_data="buy_video_30s"),
                InlineKeyboardButton("💳 Nạp Lượt 60s (5,000đ)", callback_data="buy_video_60s")
            ],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "⚠️ <b>Bạn chưa có lượt đăng video nào!</b>\n\n"
            "• Gói 30s: <b>2,000 VNĐ / 1 lượt</b>\n"
            "• Gói 60s: <b>5,000 VNĐ / 1 lượt</b>\n\n"
            "👉 Vui lòng bấm chọn gói bên dưới để quét mã QR MB Bank nhận lượt ngay:",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    # 3. Lấy file video từ tin nhắn
    video_obj = None
    if update.message.video:
        video_obj = update.message.video
    elif update.message.document:
        mime = update.message.document.mime_type or ""
        name = (update.message.document.file_name or "").lower()
        if mime.startswith("video/") or name.endswith((".mp4", ".mov", ".m4v")):
            video_obj = update.message.document

    if not video_obj:
        return

    # Giới hạn kích thước file Telegram (tối đa 50MB)
    if video_obj.file_size and video_obj.file_size > 50 * 1024 * 1024:
        await update.message.reply_text("❌ Video quá lớn (> 50MB). Vui lòng gửi video dung lượng nhẹ hơn!")
        return

    wait_msg = await update.message.reply_text(
        "⏳ <i>Đang tải video và kiểm tra thời lượng...</i>",
        parse_mode=ParseMode.HTML
    )

    try:
        # Tải video vào bộ nhớ
        file_handle = await video_obj.get_file()
        buf = io.BytesIO()
        await file_handle.download_to_memory(buf)
        video_bytes = buf.getvalue()

        # 4. Kiểm tra độ dài video (tối đa 60s)
        duration = check_video_duration(video_bytes)
        # Cho phép sai số nhỏ 0.5s do encoding (60.5s)
        if duration > 60.5:
            await wait_msg.edit_text(
                f"❌ <b>VIDEO VƯỢT QUÁ 60 GIÂY!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⏱️ Thời lượng video của bạn: <b>{duration:.1f} giây</b>\n"
                f"⚠️ Hệ thống hỗ trợ đăng video <b>tối đa 60 giây</b>.\n\n"
                f"👉 <i>Vui lòng dùng app chỉnh sửa cắt ngắn video lại dưới 60s và gửi lại nhé! (Bạn chưa bị trừ lượt đăng)</i>",
                parse_mode=ParseMode.HTML
            )
            return

        # Xác định gói tương ứng:
        # - Nếu video > 30.5s: bắt buộc dùng gói 60s
        # - Nếu video <= 30.5s:
        #   + Nếu có lượt 30s -> ưu tiên dùng 30s
        #   + Nếu không có lượt 30s nhưng CÓ lượt 60s -> dùng luôn lượt 60s (tiện lợi, không bắt nạp thêm)
        #   + Nếu cả 2 đều hết -> báo nạp gói 30s (2,000đ)
        credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
        credits_60s = sess.get("video_credits_60s", 0)

        if duration > 30.5:
            pkg = "60s"
        else:
            if credits_30s > 0:
                pkg = "30s"
            elif credits_60s > 0:
                pkg = "60s"
            else:
                pkg = "30s"

        pkg_name = "Video 30s" if pkg == "30s" else "Video 60s"
        pkg_price = "2,000đ" if pkg == "30s" else "5,000đ"
        current_credits = credits_30s if pkg == "30s" else credits_60s

        if not is_admin and current_credits <= 0:
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"💳 Quét QR Nạp {pkg_price} (1 Lượt {pkg})", callback_data=f"buy_video_{pkg}")],
                [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
            ])
            await wait_msg.edit_text(
                f"⚠️ <b>BẠN CHƯA CÓ LƯỢT ĐĂNG {pkg_name.upper()}!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⏱️ Video bạn gửi dài: <b>{duration:.1f} giây</b> (thuộc gói <b>{pkg_name}</b>)\n"
                f"💰 Giá: <b>{pkg_price} / 1 lượt đăng</b>.\n\n"
                f"👉 <i>Vui lòng bấm nút bên dưới để quét mã QR MB Bank {pkg_price} nạp lượt ngay nhé! (Bạn chưa bị trừ lượt)</i>",
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML
            )
            return

        # 5. Lấy Locket id_token hợp lệ
        await wait_msg.edit_text("⏳ <i>Đang xác thực kết nối tài khoản Locket...</i>", parse_mode=ParseMode.HTML)
        id_token, uid, email = get_valid_token_for_user(user.id)
        if not id_token:
            await wait_msg.edit_text(
                "❌ <b>Phiên đăng nhập Locket đã hết hạn!</b>\n"
                "Vui lòng đăng nhập lại bằng lệnh: <code>/login &lt;email&gt; &lt;mật_khẩu&gt;</code>",
                parse_mode=ParseMode.HTML
            )
            return

        # 5.5. Tự động nén video nếu dung lượng > 5MB (Locket Firebase Storage giới hạn 5.5MB)
        if len(video_bytes) > 5 * 1024 * 1024:
            orig_mb = len(video_bytes) / (1024 * 1024)
            await wait_msg.edit_text(
                f"⚙️ <i>Video của bạn có dung lượng <b>{orig_mb:.1f}MB</b> (vượt quá 5MB quy định của Locket).\n"
                f"Đang tự động nén tối ưu dung lượng giữ độ nét sắc nét...</i>",
                parse_mode=ParseMode.HTML
            )
            video_bytes, was_compressed = compress_video_if_needed(video_bytes, duration)
            if was_compressed:
                new_mb = len(video_bytes) / (1024 * 1024)
                logger.info(f"Đã nén video từ {orig_mb:.2f}MB xuống {new_mb:.2f}MB thành công")

        if len(video_bytes) > 5.5 * 1024 * 1024:
            curr_mb = len(video_bytes) / (1024 * 1024)
            await wait_msg.edit_text(
                f"❌ <b>Dung lượng video quá lớn ({curr_mb:.1f}MB)!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Máy chủ Locket chỉ chấp nhận video dưới <b>5.5MB</b>.\n"
                f"👉 <i>Vui lòng dùng app chỉnh sửa hoặc xuất video ở độ phân giải 720p/1080p bitrate thấp hơn nhé! (Bạn chưa bị trừ lượt)</i>",
                parse_mode=ParseMode.HTML
            )
            return

        # 6. Đăng video lên Locket (upload Firebase + postMomentV2)
        await wait_msg.edit_text("⏳ <i>Đang tải video lên máy chủ Locket (trích xuất thumbnail & xuất bản moment)...</i>", parse_mode=ParseMode.HTML)
        caption = update.message.caption or ""
        result = upload_video_moment(id_token, uid, video_bytes, caption)

        # 7. Trừ 1 lượt tương ứng nếu là CTV
        if not is_admin:
            if pkg == "30s":
                sess["video_credits_30s"] = max(0, credits_30s - 1)
                sess["video_credits"] = sess["video_credits_30s"]
                rem_credits = sess["video_credits_30s"]
            else:
                sess["video_credits_60s"] = max(0, credits_60s - 1)
                rem_credits = sess["video_credits_60s"]
            save_user_session(user.id, sess)
            credits_info = f"<code>{rem_credits} lượt ({pkg})</code>"
        else:
            credits_info = "<b>Vô hạn (Admin)</b>"

        try:
            await wait_msg.delete()
        except Exception:
            pass

        dur_text = f"{duration:.1f}s"
        success_caption = (
            f"🎉 <b>ĐĂNG {pkg_name.upper()} LÊN LOCKET THÀNH CÔNG!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Tài khoản:</b> <code>{email}</code>\n"
            f"⏱️ <b>Thời lượng:</b> <b>{dur_text}</b> (Gói: {pkg})\n"
            f"📝 <b>Caption:</b> <i>{html.escape(caption) if caption else '(Không có)'}</i>\n"
            f"⭐ <b>Lượt up còn lại:</b> {credits_info}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"✨ <i>Video {pkg} đã được xuất bản và hiển thị ngay cho toàn bộ bạn bè trên Locket của bạn!</i>"
        )

        thumb_bytes = result.get("thumb_bytes")
        if thumb_bytes:
            await update.message.reply_photo(
                photo=io.BytesIO(thumb_bytes),
                caption=success_caption,
                parse_mode=ParseMode.HTML
            )
        else:
            await update.message.reply_text(success_caption, parse_mode=ParseMode.HTML)
        context.user_data.pop("waiting_upload_video", None)
        context.user_data.pop("selected_video_pkg", None)

    except Exception as e:
        logger.error(f"Lỗi upload video Locket: {e}", exc_info=True)
        await wait_msg.edit_text(
            f"❌ <b>Đăng video thất bại:</b> {e}\n\n"
            f"<i>(Lượt đăng của bạn vẫn được giữ nguyên, chưa bị trừ)</i>",
            parse_mode=ParseMode.HTML
        )


# =====================================================================
# HANDLER: /gold <username> [gói]
# =====================================================================
async def gold_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    
    if not context.args:
        # Nếu không có tham số: Hiển thị các nút chọn gói trực quan
        keyboard = [
            [
                InlineKeyboardButton("🌟 1 Tháng (1 điểm)", callback_data="selectpkg_1m"),
                InlineKeyboardButton("🌟 1 Năm (2 điểm)", callback_data="selectpkg_1y")
            ],
            [
                InlineKeyboardButton("🌟 Vĩnh Viễn (3 điểm)", callback_data="selectpkg_vv")
            ],
            [
                InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
            ]
        ]
        text = (
            f"👑 <b>KÍCH HOẠT LOCKET GOLD CHO KHÁCH</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⭐ Số dư điểm của bạn: <code>{ctv['points']:,}</code> điểm\n\n"
            f"👉 <b>Chọn gói muốn kích hoạt bên dưới:</b>\n"
            f"<i>(Sau khi bấm chọn gói, bot sẽ yêu cầu nhập Username của khách để kích hoạt & gửi hướng dẫn kèm link cài đặt)</i>"
        )
        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)
        else:
            await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)
        return

    raw_target = context.args[0].strip()
    clean_target = raw_target.lstrip("@")
    clean_target = re.sub(r"^https?://(?:www\.)?locket\.cam/", "", clean_target).rstrip("/")
    clean_target = re.sub(r"^https?://(?:www\.)?locket\.camera/invites/", "", clean_target).rstrip("/")
    selected_pkg = context.args[1].lower() if len(context.args) > 1 else None

    # Nếu chưa truyền gói, hiển thị nút chọn nhanh cho khách này
    if not selected_pkg or selected_pkg not in PRICING:
        keyboard = [
            [
                InlineKeyboardButton("1 Tháng (1 điểm)", callback_data=f"upgold_{clean_target}_1m"),
                InlineKeyboardButton("1 Năm (2 điểm)", callback_data=f"upgold_{clean_target}_1y")
            ],
            [
                InlineKeyboardButton("Vĩnh Viễn (3 điểm)", callback_data=f"upgold_{clean_target}_vv")
            ],
            [
                InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
            ]
        ]
        await update.message.reply_text(
            f"👤 Khách hàng: <b>@{clean_target}</b>\n"
            f"⭐ Số dư của bạn: <code>{ctv['points']}</code> điểm\n\n"
            f"Vui lòng chọn gói muốn kích hoạt:",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.HTML
        )
        return

    await execute_up_gold(update, context, user, ctv, clean_target, selected_pkg)

async def execute_up_gold(update_or_query, context: ContextTypes.DEFAULT_TYPE, user, ctv, raw_target: str, pkg_key: str):
    pkg = PRICING[pkg_key]
    required_points = pkg["points"]

    # Xác định chat_id
    if hasattr(update_or_query, "effective_chat") and update_or_query.effective_chat:
        chat_id = update_or_query.effective_chat.id
    elif hasattr(update_or_query, "message") and update_or_query.message and update_or_query.message.chat:
        chat_id = update_or_query.message.chat.id
    else:
        chat_id = user.id

    if ctv["points"] < required_points and not ctv.get("is_admin"):
        needed = required_points - ctv["points"]
        needed_amount = needed * RATE_PER_POINT
        keyboard = [
            [InlineKeyboardButton(f"💳 Tạo Mã QR Nạp {needed} Điểm ({needed_amount:,}đ)", callback_data=f"quicknap_{needed}")],
            [InlineKeyboardButton("👥 Nhóm Hỗ Trợ CTV (t.me/ctvlocket)", url=CTV_GROUP_URL)]
        ]
        await context.bot.send_message(
            chat_id=chat_id,
            text=(
                f"❌ <b>Số dư điểm không đủ!</b>\n"
                f"Gói <b>{pkg['name']}</b> cần <b>{required_points} điểm</b> ({required_points*RATE_PER_POINT:,}đ), nhưng bạn chỉ có <b>{ctv['points']} điểm</b>.\n"
                f"👉 Cần nạp thêm: <b>{needed} điểm</b> (tương đương <b>{needed_amount:,} VNĐ</b>).\n\n"
                f"Bấm nút bên dưới để tạo mã QR nạp tiền tự động qua MB Bank:"
            ),
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.HTML
        )
        return

    wait_msg = await context.bot.send_message(
        chat_id=chat_id,
        text="🔍 <i>Đang kiểm tra tài khoản Locket...</i>",
        parse_mode=ParseMode.HTML
    )

    uid, avatar, clean_username = resolve_locket_username(raw_target)
    if not uid:
        try:
            await wait_msg.edit_text(
                f"❌ <b>Không tìm thấy tài khoản Locket:</b> <code>@{clean_username}</code>\n"
                f"Vui lòng kiểm tra lại chính xác username trên Locket hoặc gửi link mời kết bạn (invites)!",
                parse_mode=ParseMode.HTML
            )
        except Exception:
            await context.bot.send_message(
                chat_id=chat_id,
                text=(
                    f"❌ <b>Không tìm thấy tài khoản Locket:</b> <code>@{clean_username}</code>\n"
                    f"Vui lòng kiểm tra lại chính xác username trên Locket hoặc gửi link mời kết bạn (invites)!"
                ),
                parse_mode=ParseMode.HTML
            )
        return

    # Tính hạn dùng
    now = datetime.datetime.now(datetime.timezone.utc)
    if pkg["days"]:
        exp_dt = now + datetime.timedelta(days=pkg["days"])
        exp_str = exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        exp_display = exp_dt.strftime("%d/%m/%Y")
    else:
        exp_str = "9999-09-09T09:09:09Z"
        exp_display = "Vĩnh Viễn (09/09/9999)"

    # Cập nhật users_db.json (giữ lại các trường hiện có như dns_token, ai_credits, custom_frames)
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.setdefault("users", {})
        existing = users.get(uid, {})
        now_str = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        merged = dict(existing)
        merged.update({
            "name": clean_username,
            "status": "active",
            "package_id": pkg_key,
            "package_name": f"Gói {pkg['name']}",
            "expires_at": exp_str,
            "created_at": existing.get("created_at", now_str),
            "last_seen": now_str,
            "ip_locked": False,
            "dns_token": existing.get("dns_token") or uuid.uuid4().hex[:16],
            "created_by": user.id,
            "created_by_name": user.full_name,
            "note": f"CTV {user.full_name} kích hoạt gói {pkg['name']}"
        })
        merged.pop("cancelled_at", None)
        users[uid] = merged
        save_users_db(db)

    # Đồng bộ API server Cloud
    sync_user_to_server({
        "uid": uid,
        "name": clean_username,
        "status": "active",
        "package_id": pkg_key,
        "package_name": f"Gói {pkg['name']}",
        "expires_at": exp_str,
        "ip_locked": False,
        "created_by": user.id,
        "created_by_name": user.full_name,
        "note": f"CTV {user.full_name} kích hoạt"
    })

    # Trừ điểm CTV
    if not ctv.get("is_admin"):
        ctv_db = load_ctv_db()
        ctv_db["ctvs"][str(user.id)]["points"] -= required_points
        ctv_db["ctvs"][str(user.id)]["total_spent"] = ctv_db["ctvs"][str(user.id)].get("total_spent", 0) + required_points
        save_ctv_db(ctv_db)
        remaining_points = ctv_db["ctvs"][str(user.id)]["points"]
    else:
        remaining_points = ctv["points"]

    caption_ctv = (
        f"✅ <b>KÍCH HOẠT LOCKET GOLD THÀNH CÔNG!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Người dùng:</b> <code>@{clean_username}</code>\n"
        f"🆔 <b>UID:</b> <code>{uid}</code>\n"
        f"📦 <b>Gói dịch vụ:</b> <code>{pkg['name']}</code>\n"
        f"⏰ <b>Hạn sử dụng:</b> <b>{exp_display}</b>\n"
        f"💰 <b>Điểm đã trừ:</b> <code>-{required_points} điểm</code>\n"
        f"⭐ <b>Số dư còn lại:</b> <code>{remaining_points:,} điểm</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📲 <i>Tài khoản đã được duyệt trên hệ thống! Vui lòng copy hướng dẫn bên dưới gửi cho khách cài đặt.</i>"
    )

    try:
        await wait_msg.delete()
    except Exception:
        pass

    # Gửi thông báo thành công cho CTV (có ảnh avatar nếu tìm được)
    if avatar:
        try:
            await context.bot.send_photo(chat_id=chat_id, photo=avatar, caption=caption_ctv, parse_mode=ParseMode.HTML)
        except Exception:
            await context.bot.send_message(chat_id=chat_id, text=caption_ctv, parse_mode=ParseMode.HTML)
    else:
        await context.bot.send_message(chat_id=chat_id, text=caption_ctv, parse_mode=ParseMode.HTML)

    # Gửi tin nhắn hướng dẫn cài đặt file cấu hình kèm link MediaFire cho khách hàng
    instruction_text = (
        f"📋 <b>HƯỚNG DẪN CÀI ĐẶT LOCKET GOLD (GỬI CHO KHÁCH):</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Khách hàng:</b> <code>@{clean_username}</code>\n"
        f"📦 <b>Gói dịch vụ:</b> <b>{pkg['name']}</b>\n"
        f"⏰ <b>Hạn sử dụng:</b> <b>{exp_display}</b>\n\n"
        f"🔗 <b>LINK TẢI FILE CẤU HÌNH (MOBILECONFIG):</b>\n"
        f"👉 <code>{MOBILECONFIG_URL}</code>\n\n"
        f"📲 <b>CÁC BƯỚC CÀI ĐẶT TRÊN IPHONE (CHỈ 1 PHÚT):</b>\n"
        f"1️⃣ <b>Tải file:</b> Mở link trên bằng trình duyệt <b>Safari</b> ➜ Bấm tải file về ➜ Bấm <b>Cho phép (Allow)</b> khi có thông báo.\n\n"
        f"2️⃣ <b>Cài hồ sơ:</b> Vào <b>Cài đặt (Settings)</b> trên máy ➜ Chọn mục <b>Đã tải về hồ sơ (Profile Downloaded)</b> ➜ Bấm <b>Cài đặt (Install)</b> ở góc trên bên phải ➜ Nhập mật mã mở máy (nếu có) ➜ Tiếp tục bấm <b>Cài đặt</b>.\n\n"
        f"3️⃣ <b>Bật tin cậy chứng chỉ:</b> Vào <b>Cài đặt (Settings)</b> ➜ <b>Cài đặt chung (General)</b> ➜ <b>Giới thiệu (About)</b> ➜ Kéo xuống dưới cùng chọn <b>Cài đặt tin cậy chứng nhận (Certificate Trust Settings)</b> ➜ Tìm chứng chỉ <b>Locket Gold CA</b> và gạt <b>BẬT XANH</b> ➜ Bấm Tiếp tục.\n\n"
        f"4️⃣ <b>Hoàn tất:</b> Vuốt tắt hoàn toàn ứng dụng Locket (thoát đa nhiệm) rồi mở lại để nhận <b>Locket Gold</b>! ✨\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💬 <i>Mẹo: CTV có thể copy hoặc chuyển tiếp tin nhắn này gửi thẳng cho khách hàng!</i>"
    )

    download_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📥 Tải File Cấu Hình (MediaFire)", url=MOBILECONFIG_URL)
        ]
    ])

    await context.bot.send_message(
        chat_id=chat_id,
        text=instruction_text,
        reply_markup=download_keyboard,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=False
    )

# =====================================================================
# HANDLER CALLBACK CHỌN GÓI GOLD QUA NÚT
# =====================================================================
async def upgold_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user = query.from_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")

    if data.startswith("upgold_"):
        remaining = data[len("upgold_"):]
        if "_" in remaining:
            raw_target, pkg_key = remaining.rsplit("_", 1)
            if pkg_key in PRICING:
                try:
                    await query.message.delete()
                except Exception:
                    pass
                await execute_up_gold(query, context, user, ctv, raw_target, pkg_key)
                return
    logger.warning(f"Dữ liệu callback upgold không hợp lệ: {data}")

async def selectpkg_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        pkg_key = query.data.split("_")[1]
    except Exception:
        return
    pkg = PRICING.get(pkg_key)
    if not pkg:
        return

    user = query.from_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    current_pts = ctv.get("points", 0)
    current_money = current_pts * RATE_PER_POINT
    pkg_pts = pkg["points"]
    pkg_money = pkg_pts * RATE_PER_POINT

    context.user_data["waiting_gold_pkg"] = pkg_key

    if current_pts >= pkg_pts or ctv.get("is_admin"):
        balance_info = (
            f"💰 <b>Giá gói:</b> <b>{pkg_money:,} VNĐ</b> ({pkg_pts} điểm)\n"
            f"⭐ <b>Số dư hiện có:</b> <b>{current_money:,} VNĐ</b> ({current_pts} điểm) ✅ <i>(Đủ số dư kích hoạt)</i>\n"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Chọn Gói Khác", callback_data="gold_menu_prompt")],
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
    else:
        needed_pts = pkg_pts - current_pts
        needed_money = needed_pts * RATE_PER_POINT
        balance_info = (
            f"💰 <b>Giá gói:</b> <b>{pkg_money:,} VNĐ</b> ({pkg_pts} điểm)\n"
            f"⭐ <b>Số dư hiện có:</b> <b>{current_money:,} VNĐ</b> ({current_pts} điểm)\n"
            f"⚠️ <b>Số tiền cần nạp:</b> <b>{needed_money:,} VNĐ</b> (thiếu <code>{needed_pts} điểm</code>)\n"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"💳 Quét QR Nạp Ngay {needed_money:,}đ (MB Bank)", callback_data=f"quicknap_{needed_pts}")],
            [InlineKeyboardButton("🔄 Chọn Gói Khác", callback_data="gold_menu_prompt")],
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])

    text = (
        f"📦 Bạn đã chọn: <b>Gói {pkg['name']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{balance_info}\n"
        f"👉 <b>Vui lòng gửi Username hoặc Link Locket của bạn (hoặc của khách):</b>\n"
        f"<i>(Ví dụ: <code>hieu2006</code> hoặc <code>https://locket.cam/hieu2006</code>)</i>\n\n"
        f"<i>(Bấm nút Hủy bên dưới nếu muốn chọn lại gói khác)</i>"
    )

    try:
        await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)
    except Exception:
        await query.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

async def general_menu_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user = query.from_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    if data == "main_menu":
        user_points = ctv.get("points", 0)
        user_money = user_points * RATE_PER_POINT
        msg = (
            f"👑 <b>HỆ THỐNG MUA & KÍCH HOẠT LOCKET GOLD</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👋 Xin chào <b>{user.full_name}</b>!\n"
            f"⭐ <b>Số dư hiện có:</b> <code>{user_points:,}</code> điểm (tương đương <b>{user_money:,} VNĐ</b>)\n"
            f"💵 <b>Tỷ lệ nạp tiền:</b> <code>1 điểm = 5,000 VNĐ</code>\n\n"
            f"💎 <b>BẢNG GIÁ CÁC GÓI:</b>\n"
            f"• <b>Gói 1 Tháng:</b> <b>5,000 VNĐ</b> (1 điểm)\n"
            f"• <b>Gói 1 Năm:</b> <b>10,000 VNĐ</b> (2 điểm)\n"
            f"• <b>Gói Vĩnh Viễn:</b> <b>15,000 VNĐ</b> (3 điểm)\n\n"
            f"👉 <b>Chọn chức năng hoặc chọn gói bên dưới để thao tác:</b>"
        )
        if is_admin:
            msg += "\n\n👑 <i>(Bạn là Admin: Bấm 'Menu Quản Trị Admin')</i>"
        try:
            await query.edit_message_text(msg, reply_markup=get_main_inline_keyboard(is_admin), parse_mode=ParseMode.HTML)
        except Exception:
            await query.message.reply_text(msg, reply_markup=get_main_inline_keyboard(is_admin), parse_mode=ParseMode.HTML)

    elif data == "gold_menu_prompt":
        keyboard = [
            [
                InlineKeyboardButton("🌟 1 Tháng (1 điểm)", callback_data="selectpkg_1m"),
                InlineKeyboardButton("🌟 1 Năm (2 điểm)", callback_data="selectpkg_1y")
            ],
            [
                InlineKeyboardButton("🌟 Vĩnh Viễn (3 điểm)", callback_data="selectpkg_vv")
            ],
            [
                InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
            ]
        ]
        text = (
            f"👑 <b>KÍCH HOẠT LOCKET GOLD CHO KHÁCH</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⭐ Số dư điểm của bạn: <code>{ctv['points']:,}</code> điểm\n\n"
            f"👉 <b>Chọn gói muốn kích hoạt bên dưới:</b>"
        )
        try:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)
        except Exception:
            await query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

    elif data == "pic_frame_prompt":
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data.pop("waiting_pic_username", None)
        context.user_data["waiting_pic_input"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
        text = (
            f"🖼️ <b>CÀI ĐẶT KHUNG VIỀN RIÊNG CHO KHÁCH</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👉 <b>Vui lòng gửi Username hoặc Link Locket của khách bạn muốn CÀI KHUNG:</b>\n"
            f"<i>(Ví dụ: <code>hieu2006</code> hoặc gõ nhanh <code>/pic &lt;username&gt;</code>)</i>\n\n"
            f"<i>(Bấm nút bên dưới nếu bạn muốn quay lại)</i>"
        )
        await query.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "cancel_gold_prompt":
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data["waiting_cancel_gold"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
        text = (
            f"❌ <b>HỦY GÓI GOLD CỦA KHÁCH HÀNG</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👉 <b>Vui lòng gửi Username hoặc Link Locket của khách bạn muốn HỦY:</b>\n"
            f"<i>(Ví dụ: <code>hieu2006</code> hoặc link kết bạn)</i>\n\n"
            f"<i>(Bấm nút bên dưới nếu bạn muốn quay lại)</i>"
        )
        await query.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "cancel_action":
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data.pop("waiting_pic_username", None)
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
        try:
            await query.edit_message_text("✅ <b>Đã hủy thao tác thành công!</b>", reply_markup=keyboard, parse_mode=ParseMode.HTML)
        except Exception:
            await query.message.reply_text("✅ <b>Đã hủy thao tác thành công!</b>", reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "show_install_guide":
        instruction_text = (
            f"📋 <b>HƯỚNG DẪN CÀI ĐẶT LOCKET GOLD (GỬI CHO KHÁCH):</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔗 <b>LINK TẢI FILE CẤU HÌNH (MOBILECONFIG):</b>\n"
            f"👉 <code>{MOBILECONFIG_URL}</code>\n\n"
            f"📲 <b>CÁC BƯỚC CÀI ĐẶT TRÊN IPHONE (CHỈ 1 PHÚT):</b>\n"
            f"1️⃣ <b>Tải file:</b> Mở link trên bằng trình duyệt <b>Safari</b> ➜ Bấm tải file về ➜ Chọn <b>Cho phép (Allow)</b>.\n"
            f"2️⃣ <b>Cài hồ sơ:</b> Vào <b>Cài đặt (Settings)</b> trên máy ➜ Chọn mục <b>Đã tải về hồ sơ (Profile Downloaded)</b> ➜ Bấm <b>Cài đặt (Install)</b> góc phải trên ➜ Nhập mật mã mở máy (nếu có) ➜ Xác nhận <b>Cài đặt</b>.\n"
            f"3️⃣ <b>Bật tin cậy chứng chỉ:</b> Vào <b>Cài đặt (Settings)</b> ➜ <b>Cài đặt chung (General)</b> ➜ <b>Giới thiệu (About)</b> ➜ Kéo xuống dưới cùng chọn <b>Cài đặt tin cậy chứng nhận (Certificate Trust Settings)</b> ➜ Tìm chứng chỉ <b>Locket Gold CA</b> và gạt <b>BẬT XANH</b> ➜ Bấm Tiếp tục.\n"
            f"4️⃣ <b>Hoàn tất:</b> Vuốt tắt hoàn toàn app Locket (thoát đa nhiệm) rồi mở lại để nhận <b>Locket Gold</b>! ✨\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💬 <i>Mẹo: Nhấn giữ tin nhắn này để Sao chép hoặc Chuyển tiếp gửi cho khách hàng!</i>"
        )
        download_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📥 Tải File Cấu Hình (MediaFire)", url=MOBILECONFIG_URL)],
            [InlineKeyboardButton("👥 Nhóm CTV Locket", url=CTV_GROUP_URL)],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
        await query.message.reply_text(instruction_text, reply_markup=download_keyboard, parse_mode=ParseMode.HTML)

    elif data == "check_account_info":
        current_money = ctv['points'] * RATE_PER_POINT
        db = load_users_db()
        users = db.get("users", {})
        my_customers = []
        for u, info in users.items():
            if is_admin or info.get("created_by") == user.id:
                my_customers.append((u, info))

        active_count = sum(1 for _, info in my_customers if info.get("status") == "active")
        total_count = len(my_customers)

        sess = get_user_session(user.id)
        if sess:
            credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
            credits_60s = sess.get("video_credits_60s", 0)
            c30_str = "Vô hạn (Admin)" if is_admin else f"{credits_30s} lượt"
            c60_str = "Vô hạn (Admin)" if is_admin else f"{credits_60s} lượt"
            locket_status = (
                f"📱 <b>Tài khoản Locket:</b> <code>{sess.get('email')}</code> (🟢 Đã kết nối)\n"
                f"🆔 <b>Locket UID:</b> <code>{sess.get('uid')}</code>\n"
                f"📹 <b>Lượt up video 30s (2k):</b> <b>{c30_str}</b>\n"
                f"🎥 <b>Lượt up video 60s (5k):</b> <b>{c60_str}</b>\n"
            )
        else:
            locket_status = (
                f"📱 <b>Tài khoản Locket:</b> <i>Chưa đăng nhập</i> ⚪\n"
                f"👉 <i>Gõ <code>/login &lt;email&gt; &lt;pass&gt;</code> để đăng nhập up video 30s & 60s!</i>\n"
            )

        text = (
            f"📊 <b>THỐNG KÊ TÀI KHOẢN {'ADMIN' if is_admin else 'CTV'}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Tên:</b> {user.full_name}\n"
            f"⭐ <b>Số dư điểm CTV:</b> <code>{ctv['points']:,}</code> điểm (<b>{current_money:,} VNĐ</b>)\n"
            f"👥 <b>Tổng khách đã kích hoạt:</b> <code>{total_count}</code> người (<b>{active_count}</b> đang hoạt động)\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{locket_status}"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👥 Nhóm riêng CTV: <a href=\"{CTV_GROUP_URL}\">{CTV_GROUP_URL}</a>"
        )
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("👑 Kích Hoạt Gold", callback_data="gold_menu_prompt"),
                InlineKeyboardButton("📹 Up Video 30s", callback_data="select_up_30s")
            ],
            [
                InlineKeyboardButton("🎥 Up Video 60s", callback_data="select_up_60s"),
                InlineKeyboardButton("💳 Nạp Tiền MB Bank", callback_data="quicknap_menu")
            ],
            [
                InlineKeyboardButton("👥 Nhóm Dành Riêng Cho CTV", url=CTV_GROUP_URL),
                InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")
            ]
        ])
        await query.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "quicknap_menu":
        current_money = ctv['points'] * RATE_PER_POINT
        keyboard = [
            [
                InlineKeyboardButton("1 Điểm (5,000đ)", callback_data="quicknap_1"),
                InlineKeyboardButton("2 Điểm (10,000đ)", callback_data="quicknap_2"),
                InlineKeyboardButton("3 Điểm (15,000đ)", callback_data="quicknap_3")
            ],
            [
                InlineKeyboardButton("5 Điểm (25,000đ)", callback_data="quicknap_5"),
                InlineKeyboardButton("10 Điểm (50,000đ)", callback_data="quicknap_10")
            ],
            [
                InlineKeyboardButton("20 Điểm (100,000đ)", callback_data="quicknap_20"),
                InlineKeyboardButton("50 Điểm (250,000đ)", callback_data="quicknap_50")
            ],
            [
                InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
            ]
        ]
        nap_msg = (
            f"💳 <b>NẠP TIỀN / NẠP ĐIỂM (MB BANK)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💵 <b>Tỷ lệ nạp:</b> <code>1 điểm = 5,000 VNĐ</code>\n"
            f"⭐ <b>Số dư hiện tại:</b> <code>{ctv['points']:,}</code> điểm (<b>{current_money:,} VNĐ</b>)\n\n"
            f"👉 <b>Chọn số tiền / số điểm bạn cần nạp bên dưới:</b>"
        )
        await query.message.reply_text(nap_msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

    elif data == "admin_menu":
        if is_admin:
            await show_admin_panel(query, context)

    elif data == "adm_view_ctvlist":
        if not is_admin:
            return
        db = load_ctv_db()
        ctvs = db.get("ctvs", {})
        text = "📋 <b>DANH SÁCH TOÀN BỘ CTV:</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        if not ctvs:
            text += "Chưa có CTV nào."
        for uid, info in ctvs.items():
            role = "👑 Admin" if info.get("is_admin") else "👤 CTV"
            text += f"{role}: <b>{info.get('name')}</b> (<code>{uid}</code>) • Số dư: <b>{info.get('points', 0):,}đ</b>\n"
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Menu Admin", callback_data="admin_menu")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "adm_toggle_mode":
        if not is_admin:
            return
        users_db = load_users_db()
        current_mode = users_db.setdefault("config", {}).get("mode", "whitelist_only")
        new_mode = "all_active" if current_mode == "whitelist_only" else "whitelist_only"
        users_db["config"]["mode"] = new_mode
        save_users_db(users_db)
        try:
            requests.post(f"{SERVER_API_URL}/api/admin/config", json={"mode": new_mode}, timeout=5)
        except Exception:
            pass
        await show_admin_panel(query, context)

    elif data == "adm_guide_themctv":
        if not is_admin:
            return
        text = (
            f"➕ <b>HƯỚNG DẪN THÊM CỘNG TÁC VIÊN (CTV):</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Gõ lệnh theo cú pháp:\n"
            f"<code>/themctv &lt;telegram_id&gt; [Tên CTV]</code>\n\n"
            f"<i>Ví dụ:</i> <code>/themctv 6594643149 Minh Hieu</code>\n"
            f"<i>(Sau khi thêm, CTV sẽ tự động nhận được thông báo cấp quyền và link vào nhóm)</i>"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Menu Admin", callback_data="admin_menu")]
        ])
        await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "adm_guide_ai":
        if not is_admin:
            return
        text = (
            f"🎟️ <b>HƯỚNG DẪN CỘNG LƯỢT FILTER AI CHO KHÁCH:</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Gõ lệnh theo cú pháp:\n"
            f"<code>/congluot &lt;Username/UID/Link&gt; &lt;số_lượt&gt;</code>\n\n"
            f"<i>Ví dụ:</i> <code>/congluot dinhtuan 50</code>\n"
            f"<i>(Lệnh này có thể dùng để tặng lượt hoặc cộng bù lượt AI cho khách hàng)</i>"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Menu Admin", callback_data="admin_menu")]
        ])
        await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "adm_quick_congluot":
        if not is_admin:
            return
        context.user_data["waiting_quick_congluot"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="admin_menu")]
        ])
        await query.edit_message_text(
            "🎟️ <b>CỘNG LƯỢT FILTER AI NHANH</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <b>Vui lòng gửi thông tin theo cú pháp:</b>\n"
            "<code>&lt;Username/UID/Link&gt; &lt;Số lượt&gt;</code>\n"
            "<i>(Ví dụ: <code>dinhtuan 20</code>)</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )

    elif data == "check_ai_credits_prompt":
        clear_waiting_states(context)
        context.user_data["waiting_check_ai_credits"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="main_menu")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await query.message.reply_text(
            "🔍 <b>KIỂM TRA SỐ LƯỢT FILTER AI CỦA TÀI KHOẢN</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <b>Vui lòng gửi một trong các thông tin sau:</b>\n"
            "• <b>Username Locket</b> (Ví dụ: <code>dinhtuan</code> hoặc <code>@dinhtuan</code>)\n"
            "• <b>Link hồ sơ Locket</b> (Ví dụ: <code>locket.cam/dinhtuan</code>)\n"
            "• <b>UID Locket</b> (Chuỗi 28 ký tự)",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )

    elif data == "adm_kira_token_menu":
        if not is_admin:
            return
        from kira_token_manager import kira_token_mgr
        dash_html = kira_token_mgr.get_dashboard_html()
        kb = get_kira_token_inline_keyboard()
        await query.edit_message_text(dash_html, reply_markup=kb, parse_mode=ParseMode.HTML)

    elif data == "adm_kira_add":
        if not is_admin:
            return
        context.user_data["waiting_add_kira_tokens"] = True
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="adm_kira_token_menu")]
        ])
        await query.edit_message_text(
            "➕ <b>THÊM TOKEN KIRA AI (kira-2.5-image)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <b>Vui lòng gửi danh sách Token Kira AI của bạn vào đây:</b>\n\n"
            "<i>• Có thể gửi 1 token hoặc dán danh sách nhiều token (mỗi token 1 dòng hoặc cách nhau bởi khoảng trắng).\n"
            "• Định dạng: <code>kira_...</code></i>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML
        )

    elif data == "adm_kira_next":
        if not is_admin:
            return
        from kira_token_manager import kira_token_mgr
        new_active = kira_token_mgr.rotate_next_token()
        dash_html = kira_token_mgr.get_dashboard_html()
        kb = get_kira_token_inline_keyboard()
        await query.answer("Đã chuyển sang token kế tiếp!" if new_active else "Kho rỗng!")
        await query.edit_message_text(dash_html, reply_markup=kb, parse_mode=ParseMode.HTML)

    elif data == "adm_kira_test":
        if not is_admin:
            return
        await query.answer("Đang kiểm tra token...")
        from kira_token_manager import kira_token_mgr
        res = kira_token_mgr.test_token_live()
        status_icon = "✅" if res.get("valid") else "❌"
        dash_html = kira_token_mgr.get_dashboard_html()
        dash_html = (
            f"{status_icon} <b>KẾT QUẢ TEST:</b> {res.get('message')}\n\n"
            + dash_html
        )
        kb = get_kira_token_inline_keyboard()
        await query.edit_message_text(dash_html, reply_markup=kb, parse_mode=ParseMode.HTML)

    elif data == "adm_guide_diem":
        if not is_admin:
            return
        text = (
            f"💰 <b>HƯỚNG DẪN CỘNG / TRỪ ĐIỂM CTV:</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Cộng điểm:</b> <code>/congdiem &lt;telegram_id&gt; &lt;số_điểm&gt;</code>\n"
            f"<i>Ví dụ:</i> <code>/congdiem 6594643149 10</code>\n\n"
            f"• <b>Trừ điểm:</b> <code>/trudiem &lt;telegram_id&gt; &lt;số_điểm&gt;</code>\n"
            f"<i>Ví dụ:</i> <code>/trudiem 6594643149 5</code>"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Quay Lại Menu Admin", callback_data="admin_menu")]
        ])
        await query.edit_message_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

    elif data == "up_video_prompt":
        await up_video_handler(update, context)

    elif data == "select_up_30s":
        await select_up_pkg_handler(update, context, "30s")

    elif data == "select_up_60s":
        await select_up_pkg_handler(update, context, "60s")

    elif data in ("buy_video_30s", "buy_1k_video_prompt"):
        sess = get_user_session(user.id)
        if not sess:
            await up_video_handler(update, context)
        else:
            await create_video_order(update, context, user, sess, "30s")

    elif data == "buy_video_60s":
        sess = get_user_session(user.id)
        if not sess:
            await up_video_handler(update, context)
        else:
            await create_video_order(update, context, user, sess, "60s")

    elif data == "locket_login_prompt":
        context.user_data["waiting_locket_login"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        text = (
            "🔑 <b>ĐĂNG NHẬP TÀI KHOẢN LOCKET</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <b>Vui lòng gửi Email và Mật khẩu Locket của bạn:</b>\n"
            "Cú pháp: <code>&lt;email&gt; &lt;mật_khẩu&gt;</code>\n"
            "<i>(Ví dụ: <code>abc@gmail.com 12345678</code>)</i>"
        )
        await query.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)


async def cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    has_action = False
    if context.user_data.get("waiting_gold_pkg"):
        context.user_data.pop("waiting_gold_pkg", None)
        has_action = True
    if context.user_data.get("waiting_cancel_gold"):
        context.user_data.pop("waiting_cancel_gold", None)
        has_action = True
    if context.user_data.get("waiting_pic_uid") or context.user_data.get("waiting_pic_input"):
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data.pop("waiting_pic_username", None)
        context.user_data.pop("waiting_pic_input", None)
        has_action = True
    if context.user_data.get("waiting_locket_login"):
        context.user_data.pop("waiting_locket_login", None)
        has_action = True
    if context.user_data.get("waiting_upload_video"):
        context.user_data.pop("waiting_upload_video", None)
        has_action = True

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
    ])
    if has_action:
        await update.message.reply_text("✅ Đã hủy thao tác thành công.", reply_markup=keyboard, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text("Không có thao tác nào đang chờ hủy.", reply_markup=keyboard, parse_mode=ParseMode.HTML)

async def ctv_text_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    # 1. Bắt các nút từ Reply Keyboard
    if text in ["👑 Kích Hoạt Gold", "👑 Mua / Kích Hoạt Gold"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        await gold_handler(update, context)
        return

    if text in ["📹 Đăng Video 30s", "📹 Đăng Video", "Đăng Video 30s", "Up Video", "Up Video 30s", "/up"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        await up_video_handler(update, context)
        return

    if text in ["🔑 Đăng Nhập Locket", "🔑 Đăng Nhập", "Đăng Nhập Locket", "Đăng Nhập"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data["waiting_locket_login"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "🔑 <b>ĐĂNG NHẬP TÀI KHOẢN LOCKET</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <b>Vui lòng gửi Email và Mật khẩu Locket của bạn:</b>\n"
            "Cú pháp: <code>&lt;email&gt; &lt;mật_khẩu&gt;</code>\n"
            "<i>(Ví dụ: <code>abc@gmail.com 12345678</code>)</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    if text in ["💳 Nạp Tiền MB Bank", "💳 Nạp Tiền"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        await nap_handler(update, context)
        return

    if text in ["📊 Kiểm Tra Tài Khoản", "📊 Kiểm Tra"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        await check_handler(update, context)
        return

    if text in ["📥 Hướng Dẫn & Link Cài", "📥 Hướng Dẫn"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        await huongdan_handler(update, context)
        return

    if text in ["🖼️ Đổi Khung Viền", "🖼️ Đổi Khung", "🖼️ Cài Khung Cho Khách", "🖼️ Khung Viền", "Khung Viền"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data["waiting_pic_input"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "👉 <b>Vui lòng gửi Username hoặc Link Locket của khách bạn muốn CÀI KHUNG VIỀN:</b>\n"
            "<i>(Ví dụ: <code>hieu2006</code> hoặc link kết bạn)</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    if text in ["❌ Hủy Gói Khách", "❌ Hủy Gói"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data["waiting_cancel_gold"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "👉 <b>Vui lòng gửi Username hoặc Link Locket của khách bạn muốn HỦY gói Gold:</b>\n"
            "<i>(Ví dụ: <code>hieu2006</code> hoặc link kết bạn)</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    if text in ["👥 Nhóm CTV Locket", "👥 Nhóm CTV"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        await nhom_handler(update, context)
        return

    if text in ["🛠️ Bảng Quản Trị Admin", "🛠️ Quản Trị Admin"]:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_input", None)
        context.user_data.pop("waiting_pic_uid", None)
        if is_admin:
            await show_admin_panel(update, context)
        return

    if text in ["❌ Hủy thao tác", "Hủy", "/cancel"]:
        await cancel_handler(update, context)
        return

    if text in ["✨ Mua Lượt Filter AI", "✨ Lượt Filter AI", "Mua Lượt Filter AI", "Filter AI"]:
        clear_waiting_states(context)
        await send_ai_filter_menu(update.message, context, user, edit=False)
        return

    # 1.5 Xử lý Admin thêm token Kira AI
    if context.user_data.get("waiting_add_kira_tokens") and is_admin:
        context.user_data.pop("waiting_add_kira_tokens", None)
        from kira_token_manager import kira_token_mgr
        count, added = kira_token_mgr.add_tokens(text)
        if count > 0:
            active_t = kira_token_mgr.get_active_token()
            active_mask = f"{active_t[:8]}...{active_t[-4:]}" if len(active_t) > 12 else active_t
            all_t = kira_token_mgr.get_all_tokens()
            kb = get_kira_token_inline_keyboard()
            await update.message.reply_text(
                f"✅ <b>ĐÃ THÊM THÀNH CÔNG {count} TOKEN KIRA AI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🎯 <b>Token đang kích hoạt:</b> <code>{active_mask}</code>\n"
                f"📦 <b>Tổng token trong kho:</b> <b>{len(all_t)}</b> token sẵn sàng\n"
                f"🤖 <b>Mô hình hoạt động:</b> <code>kira-2.5-image</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⚙️ <b>Cơ chế tự động:</b>\n"
                f"Khi token đang dùng hết lượt, server sẽ <b>tự động xóa vĩnh viễn key đó</b> và chuyển sang key kế tiếp để phục vụ Locket liên tục không bị gián đoạn!",
                reply_markup=kb,
                parse_mode=ParseMode.HTML
            )
        else:
            await update.message.reply_text(
                "⚠️ Không tìm thấy token hợp lệ mới (hoặc các token đã có sẵn trong kho)!\n"
                "Cú pháp: Dán các key bắt đầu bằng <code>kira_...</code>",
                parse_mode=ParseMode.HTML
            )
        return

    if context.user_data.get("waiting_ai_target"):
        pkg_key = context.user_data.pop("waiting_ai_target")
        await create_ai_filter_order(update.message, context, user, text, pkg_key)
        return

    if context.user_data.get("waiting_check_ai_credits"):
        context.user_data.pop("waiting_check_ai_credits", None)
        await check_ai_credits_for_target(update.message, text)
        return

    # 2. Xử lý trạng thái đang chờ nhập dữ liệu
    # A. Nhập Username Locket để kích hoạt Gold
    waiting_pkg = context.user_data.get("waiting_gold_pkg")
    if waiting_pkg and waiting_pkg in PRICING:
        target_username = text
        context.user_data.pop("waiting_gold_pkg", None)
        await execute_up_gold(update, context, user, ctv, target_username, waiting_pkg)
        return

    # B. Nhập Username Locket để hủy gói Gold
    if context.user_data.get("waiting_cancel_gold"):
        context.user_data.pop("waiting_cancel_gold", None)
        context.args = [text]
        await huy_handler(update, context)
        return

    # C. Nhập Username Locket để cài khung viền
    if context.user_data.get("waiting_pic_input"):
        context.user_data.pop("waiting_pic_input", None)
        await start_pic_flow(update, context, user, ctv, text)
        return

    # D. Nhập Email & Mật khẩu Locket
    if context.user_data.get("waiting_locket_login"):
        context.user_data.pop("waiting_locket_login", None)
        parts = text.strip().split()
        if len(parts) >= 2:
            email = parts[0]
            password = " ".join(parts[1:])
            await do_locket_login(update, context, user, email, password)
            return
        else:
            await update.message.reply_text(
                "⚠️ Vui lòng gửi đầy đủ cả Email và Mật khẩu cách nhau bởi dấu cách!\nVí dụ: <code>abc@gmail.com matkhau123</code>",
                parse_mode=ParseMode.HTML
            )
            return

async def huongdan_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    instruction_text = (
        f"📋 <b>HƯỚNG DẪN CÀI ĐẶT LOCKET GOLD (GỬI CHO KHÁCH):</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 <b>LINK TẢI FILE CẤU HÌNH (MOBILECONFIG):</b>\n"
        f"👉 <code>{MOBILECONFIG_URL}</code>\n\n"
        f"📲 <b>CÁC BƯỚC CÀI ĐẶT TRÊN IPHONE (CHỈ 1 PHÚT):</b>\n"
        f"1️⃣ <b>Tải file:</b> Mở link trên bằng trình duyệt <b>Safari</b> ➜ Bấm tải về ➜ Chọn <b>Cho phép (Allow)</b>.\n"
        f"2️⃣ <b>Cài hồ sơ:</b> Vào <b>Cài đặt (Settings)</b> trên máy ➜ Chọn mục <b>Đã tải về hồ sơ (Profile Downloaded)</b> ➜ Bấm <b>Cài đặt (Install)</b> góc phải trên ➜ Nhập mật mã mở máy (nếu có) ➜ Xác nhận <b>Cài đặt</b>.\n"
        f"3️⃣ <b>Bật tin cậy chứng chỉ:</b> Vào <b>Cài đặt (Settings)</b> ➜ <b>Cài đặt chung (General)</b> ➜ <b>Giới thiệu (About)</b> ➜ Kéo xuống dưới cùng chọn <b>Cài đặt tin cậy chứng nhận (Certificate Trust Settings)</b> ➜ Tìm chứng chỉ <b>Locket Gold CA</b> và gạt <b>BẬT XANH</b> ➜ Bấm Tiếp tục.\n"
        f"4️⃣ <b>Hoàn tất:</b> Vuốt tắt hoàn toàn app Locket (thoát đa nhiệm) rồi mở lại để nhận <b>Locket Gold</b>! ✨\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💬 <i>Mẹo: Nhấn giữ tin nhắn này để Sao chép hoặc Chuyển tiếp gửi cho khách hàng!</i>"
    )
    download_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📥 Tải File Cấu Hình (MediaFire)", url=MOBILECONFIG_URL)
        ],
        [
            InlineKeyboardButton("👥 Nhóm CTV Locket", url=CTV_GROUP_URL),
            InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
        ]
    ])
    await update.message.reply_text(instruction_text, reply_markup=download_keyboard, parse_mode=ParseMode.HTML)


# =====================================================================
# HANDLER: /huy <username>
# =====================================================================
async def huy_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")

    if not context.args:
        context.user_data["waiting_cancel_gold"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "👉 <b>Vui lòng gửi Username hoặc Link Locket của khách bạn muốn HỦY gói Gold:</b>\n"
            "<i>(Ví dụ: <code>hieu2006</code> hoặc link kết bạn)</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    raw_target = context.args[0].strip()
    uid, _, clean_username = resolve_locket_username(raw_target)
    target_id = uid or raw_target

    db = load_users_db()
    users = db.get("users", {})

    found_uid = None
    if target_id in users:
        found_uid = target_id
    else:
        for u, info in users.items():
            if info.get("name", "").lower() == clean_username.lower():
                found_uid = u
                break

    if not found_uid:
        await update.message.reply_text(
            f"❌ <b>Không tìm thấy dữ liệu Gold cho:</b> <code>{raw_target}</code> trong hệ thống!",
            parse_mode=ParseMode.HTML
        )
        return

    target_user = users[found_uid]
    # Phân quyền: CTV chỉ được hủy người do mình up (Admin được hủy tất cả)
    if not ctv.get("is_admin") and target_user.get("created_by") != user.id:
        await update.message.reply_text(
            "🚫 <b>Không có quyền!</b> Bạn chỉ có thể hủy những khách hàng do chính bạn đã kích hoạt Gold.",
            parse_mode=ParseMode.HTML
        )
        return

    # Khóa gói Gold
    target_user["status"] = "blocked"
    target_user["expires_at"] = "expired"
    target_user["note"] = f"Đã hủy bởi {user.full_name} ({user.id})"
    save_users_db(db)

    # Sync lên server
    sync_user_to_server({
        "uid": found_uid,
        "status": "blocked",
        "expires_at": "expired"
    })

    await update.message.reply_text(
        f"❌ <b>ĐÃ HỦY GÓI GOLD THÀNH CÔNG!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Người dùng:</b> <code>@{target_user.get('name', clean_username)}</code>\n"
        f"🆔 <b>UID:</b> <code>{found_uid}</code>\n"
        f"⛔ <b>Trạng thái:</b> <b>Đã khóa / Hết hạn</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Thiết bị này sẽ không thể dùng các tính năng Gold được nữa!</i>",
        parse_mode=ParseMode.HTML
    )

# =====================================================================
# HANDLER: /pic <username> (CÀI ĐẶT KHUNG VIỀN LOCKET CHO USER)
# =====================================================================
async def pic_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")

    if not context.args:
        context.user_data.pop("waiting_gold_pkg", None)
        context.user_data.pop("waiting_cancel_gold", None)
        context.user_data.pop("waiting_pic_uid", None)
        context.user_data["waiting_pic_input"] = True
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")],
            [InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")]
        ])
        await update.message.reply_text(
            "🖼️ <b>CÀI ĐẶT KHUNG VIỀN RIÊNG CHO KHÁCH</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "👉 <b>Vui lòng gửi Username hoặc Link Locket của khách bạn muốn cài khung viền:</b>\n"
            "<i>(Ví dụ: <code>hieu2006</code> hoặc gõ nhanh: <code>/pic hieu2006</code>)</i>",
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML
        )
        return

    raw_target = context.args[0].strip()
    await start_pic_flow(update, context, user, ctv, raw_target)

async def start_pic_flow(update: Update, context: ContextTypes.DEFAULT_TYPE, user, ctv, raw_target: str):
    is_admin = ctv.get("is_admin", False)
    uid, avatar, clean_username = resolve_locket_username(raw_target)
    target_id = uid or raw_target

    db = load_users_db()
    users = db.get("users", {})

    found_uid = None
    if target_id in users:
        found_uid = target_id
    else:
        for u, info in users.items():
            if info.get("name", "").lower() == clean_username.lower():
                found_uid = u
                break

    if not found_uid and uid:
        found_uid = uid

    if not found_uid:
        await update.message.reply_text(
            f"❌ <b>Không tìm thấy tài khoản Locket:</b> <code>{raw_target}</code>\n"
            f"Vui lòng kiểm tra lại chính xác username hoặc link kết bạn!",
            parse_mode=ParseMode.HTML
        )
        return

    target_user = users.get(found_uid)
    if target_user and not is_admin and target_user.get("created_by") != user.id:
        await update.message.reply_text(
            "🚫 <b>Không có quyền!</b> Bạn chỉ có thể cài khung viền cho khách hàng do chính bạn kích hoạt Gold.",
            parse_mode=ParseMode.HTML
        )
        return

    context.user_data.pop("waiting_gold_pkg", None)
    context.user_data.pop("waiting_cancel_gold", None)
    context.user_data.pop("waiting_pic_input", None)
    context.user_data["waiting_pic_uid"] = found_uid
    context.user_data["waiting_pic_username"] = clean_username

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ Hủy Thao Tác", callback_data="cancel_action")]
    ])

    msg = (
        f"📸 <b>BƯỚC TIẾP THEO: GỬI ẢNH KHUNG VIỀN</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Khách hàng:</b> <code>@{clean_username}</code>\n"
        f"🆔 <b>UID:</b> <code>{found_uid}</code>\n\n"
        f"👉 <b>Bây giờ bạn hãy gửi 1 ẢNH (hoặc gửi file PNG không nền)</b> để bot cài làm khung viền cho khách này nhé!\n\n"
        f"💡 <b>Lưu ý quan trọng:</b>\n"
        f"• Khung viền sẽ <b>đè lên trên</b> ảnh chụp của bạn bè trên Locket.\n"
        f"• Để không bị che mất ảnh chụp, <b>phần giữa của khung bắt buộc phải trong suốt</b>.\n"
        f"• Khi gửi ảnh trên Telegram, hãy chọn gửi dạng <b>File / Tệp tin (Document)</b> để không bị nén thành nền đen!\n"
        f"• <i>(Nếu gửi ảnh thường bị dính nền đen ở giữa, Bot sẽ tự động xử lý đục thủng nền đen ở tâm giúp bạn)</i>"
    )
    await update.message.reply_text(msg, reply_markup=keyboard, parse_mode=ParseMode.HTML)

async def pic_received_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    target_uid = context.user_data.get("waiting_pic_uid")
    if not target_uid:
        return

    clean_username = context.user_data.get("waiting_pic_username", target_uid)
    file_obj = None

    if update.message.photo:
        file_obj = await update.message.photo[-1].get_file()
    elif update.message.document:
        mime = update.message.document.mime_type or ""
        name = (update.message.document.file_name or "").lower()
        if mime.startswith("image/") or name.endswith((".png", ".jpg", ".jpeg", ".webp")):
            file_obj = await update.message.document.get_file()
        else:
            await update.message.reply_text("⚠️ Vui lòng gửi file định dạng hình ảnh (PNG, JPG, WEBP)!")
            return

    if not file_obj:
        return

    wait_msg = await update.message.reply_text("⏳ <i>Đang tải và xử lý khung viền...</i>", parse_mode=ParseMode.HTML)

    frames_dir = os.path.join(BASE_DIR, "assets", "frames")
    os.makedirs(frames_dir, exist_ok=True)

    import io
    import math
    from PIL import Image, ImageDraw

    try:
        buf = io.BytesIO()
        await file_obj.download_to_memory(buf)
        buf.seek(0)

        img = Image.open(buf)
        img = img.convert("RGBA")

        # TỰ ĐỘNG ĐỤC THỦNG CHÍNH XÁC DUY NHẤT VÙNG CỬA SỔ GIỮA (BẢO VỆ 100% NHÂN VẬT & VIỀN)
        w, h = img.size
        pixels = img.load()
        cx, cy = w // 2, h // 2

        # 1. Nếu ảnh đã có độ trong suốt ở tâm (< 50) -> Giữ nguyên 100%, không can thiệp
        if pixels[cx, cy][3] >= 50:
            cp = pixels[cx, cy]
            is_center_black = (cp[0] < 50 and cp[1] < 50 and cp[2] < 50)
            is_center_white = (cp[0] > 200 and cp[1] > 200 and cp[2] > 200)

            if is_center_black or is_center_white:
                def is_bg(p):
                    if is_center_black:
                        return p[0] < 45 and p[1] < 45 and p[2] < 45
                    if is_center_white:
                        return p[0] > 235 and p[1] > 235 and p[2] > 235
                    return False

                # Bắn 720 tia (mỗi 0.5 độ) từ tâm ra ngoài
                # Tia gặp mép khung/nhân vật/hoa văn sẽ dừng ngay lập tức
                # Tuyệt đối KHÔNG dùng Flood-fill màu vì sẽ lọt qua mép và xóa mất màu trắng của nhân vật (Kuromi, Hello Kitty, Shiro...)
                poly = []
                for i in range(720):
                    deg = i * 0.5
                    rad = math.radians(deg)
                    dx = math.cos(rad)
                    dy = math.sin(rad)
                    r = 0
                    while True:
                        x = int(round(cx + r * dx))
                        y = int(round(cy + r * dy))
                        if x < 0 or x >= w or y < 0 or y >= h:
                            poly.append((x, y))
                            break
                        p = pixels[x, y]
                        if not is_bg(p):
                            poly.append((x, y))
                            break
                        r += 1

                mask = Image.new("L", (w, h), 255)
                mask_draw = ImageDraw.Draw(mask)
                mask_draw.polygon(poly, fill=0)

                img.putalpha(mask)

                # 2. Xóa nền viền ngoài từ 4 góc (giống ảnh mẫu 20-11 để viền nổi dạng sticker)
                from collections import deque
                pixels = img.load()
                visited = set()
                for sx, sy in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
                    if (sx, sy) in visited:
                        continue
                    sp = pixels[sx, sy]
                    if sp[3] > 100 and is_bg(sp):
                        q = deque([(sx, sy)])
                        visited.add((sx, sy))
                        while q:
                            x, y = q.popleft()
                            pixels[x, y] = (0, 0, 0, 0)
                            for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                                nx, ny = x + dx, y + dy
                                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                                    visited.add((nx, ny))
                                    p = pixels[nx, ny]
                                    if p[3] > 0 and is_bg(p):
                                        q.append((nx, ny))

        # Lưu ảnh chính
        frame_filename = f"user_{target_uid}.png"
        main_path = os.path.join(frames_dir, frame_filename)
        img.save(main_path, format="PNG")

        # Lưu thêm định dạng Widget iOS
        small_path1 = os.path.join(frames_dir, f"user_{target_uid}_systemSmall@3x.png")
        small_path2 = os.path.join(frames_dir, f"user_{target_uid}_systemSmall%403x.png")
        img_small = img.resize((1024, 1024), Image.Resampling.LANCZOS)
        img_small.save(small_path1, format="PNG")
        img_small.save(small_path2, format="PNG")

        # Cập nhật users_db.json
        now_ts = int(time.time())
        db = load_users_db()
        if target_uid not in db.get("users", {}):
            now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            db.setdefault("users", {})[target_uid] = {
                "name": clean_username,
                "status": "active",
                "package_id": "custom",
                "package_name": "Gói Khung Viền",
                "expires_at": "9999-09-09T09:09:09Z",
                "created_at": now_str,
                "last_seen": now_str,
                "created_by": user.id,
                "created_by_name": user.full_name
            }
        db["users"][target_uid]["frame"] = frame_filename
        db["users"][target_uid]["frame_updated_at"] = now_ts
        save_users_db(db)

        # Đồng bộ server API
        try:
            requests.post(
                f"{SERVER_API_URL}/api/admin/users/set-frame",
                json={"uid": target_uid, "frame": frame_filename, "frame_updated_at": now_ts},
                timeout=5
            )
        except Exception:
            pass

        context.user_data.pop("waiting_pic_uid", None)
        context.user_data.pop("waiting_pic_username", None)

        try:
            await wait_msg.delete()
        except Exception:
            pass

        success_caption = (
            f"✅ <b>ĐÃ CÀI ĐẶT KHUNG VIỀN THÀNH CÔNG!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Khách hàng:</b> <code>@{clean_username}</code>\n"
            f"🆔 <b>UID:</b> <code>{target_uid}</code>\n"
            f"🖼️ <b>File khung:</b> <code>{frame_filename}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"✨ <i>Khách hàng chỉ cần mở app Locket hoặc vuốt Widget ngoài màn hình chính để nhận khung viền mới!</i>"
        )
        with open(main_path, "rb") as f:
            await update.message.reply_photo(photo=f, caption=success_caption, parse_mode=ParseMode.HTML)

    except Exception as e:
        logger.error(f"Lỗi xử lý ảnh khung: {e}", exc_info=True)
        await wait_msg.edit_text(f"❌ <b>Lỗi xử lý ảnh:</b> {e}", parse_mode=ParseMode.HTML)

# =====================================================================
# HANDLER: /check
# =====================================================================
async def check_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")
    is_admin = ctv.get("is_admin", False)

    db = load_users_db()
    users = db.get("users", {})

    my_customers = []
    for u, info in users.items():
        if is_admin or info.get("created_by") == user.id:
            my_customers.append((u, info))

    active_count = sum(1 for _, info in my_customers if info.get("status") == "active")
    total_count = len(my_customers)

    sess = get_user_session(user.id)
    if sess:
        credits_30s = sess.get("video_credits_30s", sess.get("video_credits", 0))
        credits_60s = sess.get("video_credits_60s", 0)
        c30_str = "Vô hạn (Admin)" if is_admin else f"{credits_30s} lượt"
        c60_str = "Vô hạn (Admin)" if is_admin else f"{credits_60s} lượt"
        locket_status = (
            f"📱 <b>Tài khoản Locket:</b> <code>{sess.get('email')}</code> (🟢 Đã đăng nhập)\n"
            f"🆔 <b>Locket UID:</b> <code>{sess.get('uid')}</code>\n"
            f"📹 <b>Lượt up video 30s (2k):</b> <b>{c30_str}</b>\n"
            f"🎥 <b>Lượt up video 60s (5k):</b> <b>{c60_str}</b>\n"
        )
    else:
        locket_status = (
            f"📱 <b>Tài khoản Locket:</b> <i>Chưa đăng nhập</i> ⚪\n"
            f"👉 <i>Gõ <code>/login &lt;email&gt; &lt;pass&gt;</code> để đăng nhập up video 30s & 60s!</i>\n"
        )

    text = (
        f"📊 <b>THỐNG KÊ TÀI KHOẢN {'ADMIN' if is_admin else 'CTV'}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Tên:</b> {user.full_name}\n"
        f"⭐ <b>Số dư điểm CTV:</b> <code>{ctv['points']:,}</code> điểm\n"
        f"👥 <b>Tổng khách đã kích hoạt:</b> <code>{total_count}</code> người (<b>{active_count}</b> đang hoạt động)\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{locket_status}"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📋 <b>DANH SÁCH KHÁCH HÀNG GẦN ĐÂY:</b>\n"
    )

    if not my_customers:
        text += "<i>Chưa có khách hàng nào được kích hoạt. Hãy dùng lệnh <code>/gold &lt;username&gt;</code> để bắt đầu!</i>\n"
    else:
        # Lấy 15 khách gần nhất
        for u, info in list(reversed(my_customers))[:15]:
            st = "🟢" if info.get("status") == "active" else "🔴"
            name = info.get("name", u[:6])
            pkg = info.get("package_name", "Gold")
            exp = info.get("expires_at", "")[:10]
            if "9999" in exp:
                exp = "Vĩnh viễn"
            text += f"{st} <b>@{name}</b> • {pkg} (Hạn: {exp})\n"

    text += (
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Nhóm riêng CTV: <a href=\"{CTV_GROUP_URL}\">{CTV_GROUP_URL}</a>"
    )
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("👑 Kích Hoạt Gold", callback_data="gold_menu_prompt"),
            InlineKeyboardButton("📹 Up Video 30s", callback_data="select_up_30s")
        ],
        [
            InlineKeyboardButton("🎥 Up Video 60s", callback_data="select_up_60s"),
            InlineKeyboardButton("💳 Nạp Tiền MB Bank", callback_data="quicknap_menu")
        ],
        [
            InlineKeyboardButton("👥 Nhóm Dành Riêng Cho CTV", url=CTV_GROUP_URL),
            InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
        ]
    ])
    await update.message.reply_text(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)

# =====================================================================
# HANDLER: /nap [số_điểm] (TẠO QR MB BANK & BÁO ADMIN)
# =====================================================================
async def nap_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ctv = get_or_create_ctv(user.id, user.full_name, user.username or "")

    if context.args:
        try:
            points = int(context.args[0])
            if points <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("⚠️ Số điểm nạp phải là một số nguyên dương! Ví dụ: <code>/nap 10</code>", parse_mode=ParseMode.HTML)
            return
        await create_topup_order(update, context, user, points)
    else:
        keyboard = [
            [
                InlineKeyboardButton("1 Điểm (5,000đ)", callback_data="quicknap_1"),
                InlineKeyboardButton("2 Điểm (10,000đ)", callback_data="quicknap_2"),
                InlineKeyboardButton("3 Điểm (15,000đ)", callback_data="quicknap_3")
            ],
            [
                InlineKeyboardButton("5 Điểm (25,000đ)", callback_data="quicknap_5"),
                InlineKeyboardButton("10 Điểm (50,000đ)", callback_data="quicknap_10")
            ],
            [
                InlineKeyboardButton("20 Điểm (100,000đ)", callback_data="quicknap_20"),
                InlineKeyboardButton("50 Điểm (250,000đ)", callback_data="quicknap_50")
            ],
            [
                InlineKeyboardButton("🔙 Quay Lại Menu Chính", callback_data="main_menu")
            ]
        ]
        await update.message.reply_text(
            f"💳 <b>NẠP ĐIỂM CỘNG TÁC VIÊN (MB BANK)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💵 <b>Tỷ lệ quy đổi:</b> <code>1 điểm = 5,000 VNĐ</code>\n"
            f"⭐ <b>Số dư hiện tại:</b> <code>{ctv['points']:,}</code> điểm\n\n"
            f"Chọn nhanh mốc nạp bên dưới hoặc gõ lệnh: <code>/nap &lt;số_điểm&gt;</code>:",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.HTML
        )

async def quicknap_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    points = int(query.data.split("_")[1])
    user = query.from_user
    await query.message.delete()
    await create_topup_order(query, context, user, points)

async def create_topup_order(event, context: ContextTypes.DEFAULT_TYPE, user, points: int):
    amount = points * RATE_PER_POINT
    order_id = f"NP{uuid.uuid4().hex[:6].upper()}"
    transfer_content = f"NAP {points}D {order_id}"

    # Lưu đơn nạp vào ctv_db.json
    db = load_ctv_db()
    db["topup_orders"][order_id] = {
        "order_id": order_id,
        "ctv_id": user.id,
        "ctv_name": user.full_name,
        "ctv_username": user.username or "",
        "points": points,
        "amount": amount,
        "content": transfer_content,
        "status": "pending",
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_ctv_db(db)

    # Sinh link QR VietQR
    qr_url = generate_vietqr_url(amount, transfer_content)

    ctv_text = (
        f"💳 <b>YÊU CẦU NẠP ĐIỂM CTV: #{order_id}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏦 <b>Ngân hàng:</b> <code>MB BANK</code>\n"
        f"🔢 <b>Số tài khoản:</b> <code>{BANK_ACCOUNT}</code>\n"
        f"👤 <b>Chủ tài khoản:</b> <b>{BANK_HOLDER}</b>\n"
        f"💰 <b>Số tiền cần chuyển:</b> <b>{amount:,} VNĐ</b>\n"
        f"⭐ <b>Số điểm nhận được:</b> <b>+{points} điểm</b>\n"
        f"📝 <b>Nội dung chuyển khoản:</b> <code>{transfer_content}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ <i>LƯU Ý: Quét mã QR ở trên hoặc giữ đúng nội dung chuyển khoản để Admin duyệt tự động!</i>\n"
        f"⏳ Yêu cầu nạp đã gửi đến Admin, vui lòng chờ ít phút để duyệt cộng điểm!"
    )

    # Gửi QR cho CTV
    chat_id = (
        event.effective_chat.id
        if getattr(event, "effective_chat", None)
        else (
            event.message.chat_id
            if getattr(event, "message", None)
            else user.id
        )
    )
    try:
        await context.bot.send_photo(chat_id=chat_id, photo=qr_url, caption=ctv_text, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"Lỗi gửi ảnh QR: {e}")
        try:
            await context.bot.send_message(chat_id=chat_id, text=ctv_text, parse_mode=ParseMode.HTML)
        except Exception as e2:
            logger.error(f"Lỗi gửi text QR: {e2}")

    # Gửi thông báo đến Admin
    admin_buttons = [
        [
            InlineKeyboardButton("✅ DUYỆT CỘNG ĐIỂM", callback_data=f"adm_app_{order_id}"),
            InlineKeyboardButton("❌ TỪ CHỐI", callback_data=f"adm_rej_{order_id}")
        ]
    ]
    admin_text = (
        f"🔔 <b>CÓ YÊU CẦU NẠP TIỀN MỚI!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Mã đơn:</b> <code>#{order_id}</code>\n"
        f"👤 <b>CTV:</b> {user.full_name} (@{user.username or 'Không có'}) (ID: <code>{user.id}</code>)\n"
        f"💰 <b>Số tiền:</b> <b>{amount:,} VNĐ</b>\n"
        f"⭐ <b>Quy đổi:</b> <b>+{points} điểm</b>\n"
        f"📝 <b>Cú pháp CK:</b> <code>{transfer_content}</code>\n"
        f"⏰ <b>Thời gian:</b> {datetime.datetime.now().strftime('%H:%M:%S %d/%m/%Y')}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Vui lòng kiểm tra biến động số dư MB Bank rồi bấm nút bên dưới:"
    )

    for admin_id in db.get("admin_ids", ADMIN_IDS):
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=admin_text,
                reply_markup=InlineKeyboardMarkup(admin_buttons),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Không thể gửi tin nhắn cho Admin {admin_id}: {e}")

# =====================================================================
# CALLBACK DUYỆT / HỦY NẠP TIỀN TỪ ADMIN
# =====================================================================
async def admin_topup_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    admin_user = query.from_user
    data = query.data

    db = load_ctv_db()
    if admin_user.id not in db.get("admin_ids", ADMIN_IDS):
        await query.message.reply_text("🚫 Bạn không phải là Admin!")
        return

    action = "approve" if data.startswith("adm_app_") else "reject"
    order_id = data.replace("adm_app_", "").replace("adm_rej_", "")

    order = db.get("topup_orders", {}).get(order_id)
    if not order:
        await query.edit_message_text(f"⚠️ Đơn nạp <code>#{order_id}</code> không tồn tại hoặc đã bị xóa!", parse_mode=ParseMode.HTML)
        return

    if order.get("status") != "pending":
        await query.edit_message_text(
            f"⚠️ Đơn nạp <code>#{order_id}</code> đã được xử lý trước đó ({order.get('status')})!",
            parse_mode=ParseMode.HTML
        )
        return

    ctv_id = str(order["ctv_id"])
    points = order["points"]
    amount = order["amount"]

    if action == "approve":
        order["status"] = "approved"
        order["approved_by"] = admin_user.id
        order["approved_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Cộng điểm cho CTV
        if ctv_id not in db["ctvs"]:
            db["ctvs"][ctv_id] = {
                "name": order.get("ctv_name", f"CTV {ctv_id}"),
                "username": order.get("ctv_username", ""),
                "points": 0,
                "total_spent": 0,
                "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        db["ctvs"][ctv_id]["points"] += points
        new_balance = db["ctvs"][ctv_id]["points"]
        save_ctv_db(db)

        # Cập nhật tin nhắn Admin
        await query.edit_message_text(
            f"✅ <b>ĐÃ DUYỆT ĐƠN NẠP #{order_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 CTV: {order['ctv_name']} (ID: <code>{ctv_id}</code>)\n"
            f"💰 Số tiền: <b>{amount:,} VNĐ</b>\n"
            f"⭐ Điểm cộng: <b>+{points} điểm</b> (Số dư mới: {new_balance:,} điểm)\n"
            f"👮 Người duyệt: <b>{admin_user.full_name}</b> lúc {datetime.datetime.now().strftime('%H:%M:%S %d/%m')}",
            parse_mode=ParseMode.HTML
        )

        # Báo tin vui cho CTV
        try:
            await context.bot.send_message(
                chat_id=int(ctv_id),
                text=(
                    f"🎉 <b>NẠP TIỀN THÀNH CÔNG!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Đơn nạp <b>#{order_id}</b> (+{amount:,} VNĐ) đã được Admin phê duyệt!\n"
                    f"⭐ <b>Điểm nhận được:</b> <code>+{points} điểm</code>\n"
                    f"💰 <b>Số dư hiện tại:</b> <code>{new_balance:,} điểm</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👉 Bây giờ bạn có thể kích hoạt Gold cho khách: <code>/gold &lt;username&gt;</code>"
                ),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Không thể gửi thông báo duyệt nạp cho CTV {ctv_id}: {e}")

    else:
        order["status"] = "rejected"
        order["rejected_by"] = admin_user.id
        order["rejected_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_ctv_db(db)

        await query.edit_message_text(
            f"❌ <b>ĐÃ TỪ CHỐI ĐƠN NẠP #{order_id}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 CTV: {order['ctv_name']} (ID: <code>{ctv_id}</code>)\n"
            f"💰 Số tiền: {amount:,} VNĐ\n"
            f"👮 Từ chối bởi: <b>{admin_user.full_name}</b>",
            parse_mode=ParseMode.HTML
        )

        try:
            await context.bot.send_message(
                chat_id=int(ctv_id),
                text=f"⚠️ <b>Đơn nạp #{order_id} ({amount:,} VNĐ) của bạn đã bị từ chối!</b>\nVui lòng kiểm tra lại giao dịch chuyển khoản hoặc liên hệ Admin.",
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Không thể gửi thông báo từ chối cho CTV {ctv_id}: {e}")

# =====================================================================
# LỆNH ADMIN: /themctv, /xoactv, /congdiem, /trudiem, /ctvlist, /setmode
# =====================================================================
async def themctv_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    if user.id not in db.get("admin_ids", ADMIN_IDS):
        return

    if not context.args:
        await update.message.reply_text("Cú pháp: <code>/themctv &lt;telegram_id&gt; [tên]</code>", parse_mode=ParseMode.HTML)
        return

    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Telegram ID phải là số nguyên!")
        return

    name = " ".join(context.args[1:]) if len(context.args) > 1 else f"CTV {target_id}"
    ctv = get_or_create_ctv(target_id, name)
    await update.message.reply_text(
        f"✅ Đã thêm CTV <b>{ctv['name']}</b> (ID: <code>{target_id}</code>) thành công!\n"
        f"👉 Nhóm riêng CTV: <a href=\"{CTV_GROUP_URL}\">{CTV_GROUP_URL}</a>",
        parse_mode=ParseMode.HTML
    )
    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=(
                f"🎉 Xin chào <b>{ctv['name']}</b>, bạn vừa được Admin cấp quyền <b>Cộng Tác Viên (CTV) Locket Gold</b>!\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 Hãy tham gia nhóm riêng dành cho CTV tại:\n"
                f"🔗 <a href=\"{CTV_GROUP_URL}\">{CTV_GROUP_URL}</a>\n\n"
                f"Gõ <code>/start</code> để bắt đầu sử dụng bot!"
            ),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("👥 Tham Gia Nhóm CTV", url=CTV_GROUP_URL)]]),
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass

async def congdiem_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    if user.id not in db.get("admin_ids", ADMIN_IDS):
        return

    if len(context.args) < 2:
        await update.message.reply_text("Cú pháp: <code>/congdiem &lt;telegram_id&gt; &lt;số_điểm&gt;</code>", parse_mode=ParseMode.HTML)
        return

    try:
        target_id = str(context.args[0])
        pts = int(context.args[1])
    except ValueError:
        await update.message.reply_text("ID và điểm phải là số!")
        return

    if target_id not in db["ctvs"]:
        get_or_create_ctv(int(target_id))
        db = load_ctv_db()

    db["ctvs"][target_id]["points"] += pts
    save_ctv_db(db)

    await update.message.reply_text(
        f"✅ Đã cộng <b>+{pts} điểm</b> cho CTV <code>{target_id}</code>. Số dư mới: <b>{db['ctvs'][target_id]['points']:,} điểm</b>.",
        parse_mode=ParseMode.HTML
    )
    try:
        await context.bot.send_message(
            chat_id=int(target_id),
            text=f"🎁 Bạn vừa được Admin cộng trực tiếp <b>+{pts} điểm</b>! Số dư hiện tại: <code>{db['ctvs'][target_id]['points']:,} điểm</code>.",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass

async def trudiem_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    if user.id not in db.get("admin_ids", ADMIN_IDS):
        return

    if len(context.args) < 2:
        await update.message.reply_text("Cú pháp: <code>/trudiem &lt;telegram_id&gt; &lt;số_điểm&gt;</code>", parse_mode=ParseMode.HTML)
        return

    try:
        target_id = str(context.args[0])
        pts = int(context.args[1])
    except ValueError:
        await update.message.reply_text("ID và điểm phải là số!")
        return

    if target_id not in db["ctvs"]:
        await update.message.reply_text("CTV không tồn tại!")
        return

    db["ctvs"][target_id]["points"] = max(0, db["ctvs"][target_id]["points"] - pts)
    save_ctv_db(db)

    await update.message.reply_text(
        f"✅ Đã trừ <b>-{pts} điểm</b> của CTV <code>{target_id}</code>. Số dư mới: <b>{db['ctvs'][target_id]['points']:,} điểm</b>.",
        parse_mode=ParseMode.HTML
    )

async def ctvlist_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    if user.id not in db.get("admin_ids", ADMIN_IDS):
        return

    ctvs = db.get("ctvs", {})
    text = "📋 <b>DANH SÁCH TOÀN BỘ CTV:</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
    if not ctvs:
        text += "Chưa có CTV nào."
    for uid, info in ctvs.items():
        role = "👑 Admin" if info.get("is_admin") else "👤 CTV"
        text += f"{role}: <b>{info.get('name')}</b> (<code>{uid}</code>) • Số dư: <b>{info.get('points', 0):,}đ</b>\n"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

async def setmode_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = load_ctv_db()
    if user.id not in db.get("admin_ids", ADMIN_IDS):
        return

    if not context.args:
        await update.message.reply_text("Cú pháp: <code>/setmode whitelist</code> hoặc <code>/setmode all</code>", parse_mode=ParseMode.HTML)
        return

    mode = context.args[0].lower()
    target_mode = "whitelist_only" if mode in ("whitelist", "white", "wl") else "all_active"

    users_db = load_users_db()
    users_db.setdefault("config", {})["mode"] = target_mode
    save_users_db(users_db)

    # Sync lên server
    try:
        requests.post(f"{SERVER_API_URL}/api/admin/config", json={"mode": target_mode}, timeout=5)
    except Exception:
        pass

    await update.message.reply_text(
        f"⚙️ <b>ĐÃ ĐỔI CHẾ ĐỘ MÁY CHỦ SANG:</b> <code>{target_mode}</code>\n"
        f"<i>(whitelist_only: Chỉ ai được duyệt mới lên Gold | all_active: Ai cài file cũng lên Gold)</i>",
        parse_mode=ParseMode.HTML
    )

# =====================================================================
# KHỞI CHẠY BOT QUẢN LÝ
# =====================================================================
def main():
    print("=" * 60)
    print("🤖 BOT QUẢN LÝ CTV & DUYỆT LOCKET GOLD ĐANG KHỞI ĐỘNG...")
    print(f"🏦 MB Bank: {BANK_ACCOUNT} ({BANK_HOLDER})")
    print("=" * 60)

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # Commands cho CTV & User
    app.add_handler(CommandHandler(["start", "help", "menu"], start_handler))
    app.add_handler(CommandHandler("gold", gold_handler))
    app.add_handler(CommandHandler(["huongdan", "link"], huongdan_handler))
    app.add_handler(CommandHandler(["nhom", "group", "ctv"], nhom_handler))
    app.add_handler(CommandHandler("cancel", cancel_handler))
    app.add_handler(CommandHandler("huy", huy_handler))
    app.add_handler(CommandHandler("check", check_handler))
    app.add_handler(CommandHandler("nap", nap_handler))
    app.add_handler(CommandHandler(["pic", "khung", "frame"], pic_handler))

    # Chức năng Locket Auth & Đăng Video 30s
    app.add_handler(CommandHandler(["log", "login"], login_command_handler))
    app.add_handler(CommandHandler("logout", logout_command_handler))
    app.add_handler(CommandHandler(["me", "info"], me_command_handler))
    app.add_handler(CommandHandler(["up", "upload"], up_video_handler))

    # Xử lý nhận video đăng lên Locket (tối đa 30s)
    app.add_handler(MessageHandler((filters.VIDEO | filters.Document.VIDEO | filters.Document.MimeType("video/mp4")) & ~filters.COMMAND, video_received_handler))

    # Xử lý nhận ảnh hoặc file ảnh PNG cài khung viền
    app.add_handler(MessageHandler((filters.PHOTO | filters.Document.IMAGE | filters.Document.MimeType("image/png") | filters.Document.MimeType("image/jpeg")) & ~filters.COMMAND, pic_received_handler))

    # Callbacks
    app.add_handler(CallbackQueryHandler(selectpkg_callback_handler, pattern=r"^selectpkg_"))
    app.add_handler(CallbackQueryHandler(general_menu_callback_handler, pattern=r"^(show_install_guide|check_account_info|quicknap_menu|cancel_gold_prompt|cancel_action|main_menu|gold_menu_prompt|admin_menu|adm_view_ctvlist|adm_toggle_mode|adm_guide_themctv|adm_guide_diem|adm_guide_ai|adm_quick_congluot|pic_frame_prompt|up_video_prompt|select_up_30s|select_up_60s|buy_video_30s|buy_video_60s|locket_login_prompt|buy_1k_video_prompt|check_ai_credits_prompt|adm_kira_token_menu|adm_kira_add|adm_kira_next|adm_kira_test)$"))
    app.add_handler(CallbackQueryHandler(upgold_callback_handler, pattern=r"^upgold_"))
    app.add_handler(CallbackQueryHandler(quicknap_callback_handler, pattern=r"^quicknap_"))
    app.add_handler(CallbackQueryHandler(admin_topup_callback_handler, pattern=r"^adm_(app|rej)_"))
    app.add_handler(CallbackQueryHandler(admin_video_topup_callback_handler, pattern=r"^adm_(appuv|rejuv)_"))

    # Xử lý text nhập username sau khi chọn gói hoặc cài khung
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, ctv_text_message_handler))

    # Error handler toàn cục
    async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        logger.error("Đã xảy ra ngoại lệ khi xử lý update:", exc_info=context.error)
        if isinstance(update, Update) and update.callback_query:
            try:
                await update.callback_query.answer("⚠️ Có lỗi xảy ra, vui lòng thử lại!", show_alert=True)
            except Exception:
                pass
    app.add_error_handler(global_error_handler)

    # Commands cho Admin
    app.add_handler(CommandHandler(["ai", "muaai", "filterai"], ai_command_handler))
    app.add_handler(CommandHandler(["checkai", "luotai"], checkai_command_handler))
    app.add_handler(CommandHandler(["congluot", "addai", "tangluot"], congluot_handler))
    app.add_handler(CommandHandler(["token", "kira", "kiratoken"], token_command_handler))

    # Callbacks cho Filter AI
    app.add_handler(CallbackQueryHandler(ai_filter_callback_handler, pattern=r"^(ai_filter_menu|select_aipkg_|ai_use_self_|check_ai_credits_prompt)"))
    app.add_handler(CallbackQueryHandler(ctv_ai_pay_points_callback_handler, pattern=r"^ai_pay_points_"))
    app.add_handler(CallbackQueryHandler(admin_ai_order_callback_handler, pattern=r"^adm_(appai|rejai)_"))

    app.add_handler(CommandHandler("themctv", themctv_handler))
    app.add_handler(CommandHandler("congdiem", congdiem_handler))
    app.add_handler(CommandHandler("trudiem", trudiem_handler))
    app.add_handler(CommandHandler("ctvlist", ctvlist_handler))
    app.add_handler(CommandHandler("setmode", setmode_handler))

    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
