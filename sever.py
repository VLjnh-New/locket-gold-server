from __future__ import annotations
import ai_filter_engine
try:
    import gemini_filter
except ImportError:
    gemini_filter = None
    print("⚠️ gemini_filter module not found - AI filters will use CF worker fallback")
import asyncio
import os
import io
import time
import base64
import uuid
import copy
import tempfile
import threading
import datetime
import socket
import json
import re
import requests
import httpx
import hashlib
import urllib.parse
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse, Response as BaseResponse, JSONResponse, FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import dns.message
import dns.query
import dns.rrset
import dns.rdatatype
import dns.rdataclass

# Thư viện sinh chứng chỉ SSL / Root CA
from cryptography import x509
from cryptography.x509.oid import NameOID, ExtensionOID, ExtendedKeyUsageOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
import ipaddress

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SOURCES_DB_FILE = os.path.join(BASE_DIR, "sources.json")
CURRENT_SOURCE_FILE = os.path.join(BASE_DIR, "current_source.txt")
USERS_DB_FILE = os.path.join(BASE_DIR, "users_db.json")
CTV_DB_FILE = os.path.join(BASE_DIR, "ctv_db.json")
CERT_DIR = os.path.join(BASE_DIR, "certs")
REVENUECAT_BEARER = "Bearer appl_JngFETzdodyLmCREOlwTUtXdQik"

os.makedirs(CERT_DIR, exist_ok=True)

def get_local_ip():
    try:
        import subprocess
        cmd = "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -like '*Wi-Fi*' -or $_.InterfaceAlias -like '*Ethernet*' } | Select-Object -ExpandProperty IPAddress"
        out = subprocess.check_output(["powershell", "-Command", cmd], text=True)
        for line in out.strip().splitlines():
            line = line.strip()
            if line.startswith("192.168.") or line.startswith("10.") or (line.startswith("172.") and not line.startswith("172.16.0.")):
                return line
    except Exception:
        pass
    return "192.168.1.95"

SERVER_DOMAIN_OR_IP = os.environ.get("SERVER_HOST") or "54.164.191.33"
DOH_TARGET_IP = os.environ.get("DOH_TARGET_IP") or "54.164.191.33"
DOH_TARGET_IPV6 = os.environ.get("DOH_TARGET_IPV6", "").strip()

# 1. HÀM TẠO ROOT CA VÀ SERVER SSL CERTIFICATE (CHUẨN APPLE TLS)
def generate_certificates(server_ip_or_domain: str):
    ca_key_path = os.path.join(CERT_DIR, "ca.key")
    ca_crt_path = os.path.join(CERT_DIR, "ca.crt")
    server_key_path = os.path.join(CERT_DIR, "server.key")
    server_crt_path = os.path.join(CERT_DIR, "server.crt")

    if os.path.exists(ca_key_path) and os.path.exists(ca_crt_path) and os.path.exists(server_key_path) and os.path.exists(server_crt_path):
        try:
            with open(ca_crt_path, "rb") as f:
                ca_cert_obj = x509.load_pem_x509_certificate(f.read())
            with open(ca_key_path, "rb") as f:
                ca_key_obj = serialization.load_pem_private_key(f.read(), password=None)
            with open(server_crt_path, "rb") as f:
                srv_cert_obj = x509.load_pem_x509_certificate(f.read())
            with open(server_key_path, "rb") as f:
                srv_key_obj = serialization.load_pem_private_key(f.read(), password=None)

            now_chk = datetime.datetime.now(datetime.timezone.utc)
            san_ext = srv_cert_obj.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            has_host = False
            try:
                ip_obj = ipaddress.ip_address(server_ip_or_domain)
                has_host = ip_obj in san_ext.get_values_for_type(x509.IPAddress)
            except ValueError:
                has_host = server_ip_or_domain in san_ext.get_values_for_type(x509.DNSName)

            if has_host and srv_cert_obj.not_valid_after_utc > (now_chk + datetime.timedelta(days=7)):
                print("✅ Đã tìm thấy chứng chỉ SSL và Root CA.")
                return ca_cert_obj.public_bytes(serialization.Encoding.DER)

            print(f"🔐 Đang cập nhật Server Certificate (giữ nguyên Root CA) để bổ sung SAN '{server_ip_or_domain}'...")
            san_list = list(san_ext)
            try:
                ip_obj = ipaddress.ip_address(server_ip_or_domain)
                if ip_obj not in san_ext.get_values_for_type(x509.IPAddress):
                    san_list.append(x509.IPAddress(ip_obj))
                if server_ip_or_domain not in san_ext.get_values_for_type(x509.DNSName):
                    san_list.append(x509.DNSName(server_ip_or_domain))
            except ValueError:
                if server_ip_or_domain not in san_ext.get_values_for_type(x509.DNSName):
                    san_list.append(x509.DNSName(server_ip_or_domain))

            new_srv_cert = (
                x509.CertificateBuilder()
                .subject_name(srv_cert_obj.subject)
                .issuer_name(ca_cert_obj.subject)
                .public_key(srv_key_obj.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now_chk - datetime.timedelta(days=1))
                .not_valid_after(now_chk + datetime.timedelta(days=365))
                .add_extension(x509.SubjectAlternativeName(san_list), critical=False)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
                .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, content_commitment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key_obj.public_key()), critical=False)
                .sign(ca_key_obj, hashes.SHA256())
            )
            with open(server_crt_path, "wb") as f:
                f.write(new_srv_cert.public_bytes(serialization.Encoding.PEM))
            print("✅ Đã cập nhật Server Certificate thành công (giữ nguyên Root CA).")
            return ca_cert_obj.public_bytes(serialization.Encoding.DER)
        except Exception as cert_err:
            print(f"⚠️ Lỗi kiểm tra chứng chỉ hiện có: {cert_err}")
            with open(ca_crt_path, "rb") as f:
                ca_crt_der = x509.load_pem_x509_certificate(f.read()).public_bytes(serialization.Encoding.DER)
            return ca_crt_der

    print("🔐 Đang tạo mới Root CA và Server Certificate theo chuẩn bảo mật Apple...")

    # Tạo CA Key
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "VN"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Locket Gold - Tu Quang Nam Media"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Locket Gold - Tu Quang Nam Media CA"),
    ])

    now = datetime.datetime.now(datetime.timezone.utc)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_subject)
        .issuer_name(ca_subject)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    with open(ca_key_path, "wb") as f:
        f.write(ca_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    with open(ca_crt_path, "wb") as f:
        f.write(ca_cert.public_bytes(serialization.Encoding.PEM))

    # Tạo Server Key & Cert (Hạn 365 ngày <= 398 ngày quy định của iOS 14+)
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "VN"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Locket Gold - Tu Quang Nam Media"),
        x509.NameAttribute(NameOID.COMMON_NAME, "dns.nodns.vn"),
    ])

    san_list = [
        x509.DNSName("locket-dns-locketpremium.fly.dev"),
        x509.DNSName("*.fly.dev"),
        x509.DNSName("dns.locketpremium.top"),
        x509.DNSName("*.locketpremium.top"),
        x509.DNSName("locketpremium.top"),
        x509.DNSName("dns.nodns.vn"),
        x509.DNSName("*.nodns.vn"),
        x509.DNSName("nodns.vn"),
        x509.DNSName("api.locketcamera.com"),
        x509.DNSName("*.locketcamera.com"),
        x509.DNSName("locket.camera"),
        x509.DNSName("*.locket.camera"),
        x509.DNSName("us-central1-locket-4252a.cloudfunctions.net"),
        x509.DNSName("*.cloudfunctions.net"),
        x509.DNSName("api.revenuecat.com"),
        x509.DNSName("revenuecat.com"),
        x509.DNSName("*.revenuecat.com"),
        x509.DNSName("firebaseremoteconfig.googleapis.com"),
        x509.DNSName("*.firebaseremoteconfig.googleapis.com"),
        x509.DNSName("firebaseremoteconfigrealtime.googleapis.com"),
        x509.DNSName("*.firebaseremoteconfigrealtime.googleapis.com"),
        x509.DNSName("firebaselogging.googleapis.com"),
        x509.DNSName("*.firebaselogging.googleapis.com"),
        x509.DNSName("localhost"),
        x509.DNSName("54.164.191.33"),
        x509.IPAddress(ipaddress.ip_address("54.164.191.33")),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]

    server_cert = (
        x509.CertificateBuilder()
        .subject_name(server_subject)
        .issuer_name(ca_subject)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_list), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, content_commitment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    with open(server_key_path, "wb") as f:
        f.write(server_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    with open(server_crt_path, "wb") as f:
        f.write(server_cert.public_bytes(serialization.Encoding.PEM))

    print("✅ Đã khởi tạo cặp chứng chỉ chuẩn Apple thành công!")
    return ca_cert.public_bytes(serialization.Encoding.DER)

CA_DER_BYTES = generate_certificates(SERVER_DOMAIN_OR_IP)

# 2. KHỞI TẠO FASTAPI APP
app = FastAPI(title="Locket NoDNS Gold & Up Gold Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.headers["Alt-Svc"] = "clear"
    return response

# 3. HELPER QUẢN LÝ KHO NGUỒN GOLD (SOURCES.JSON & CURRENT_SOURCE.TXT)
def load_sources_db() -> list:
    if os.path.exists(SOURCES_DB_FILE):
        try:
            with open(SOURCES_DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_sources_db(data: list):
    try:
        with open(SOURCES_DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("Lỗi lưu sources.json:", e)

def get_current_source_username() -> str:
    if os.path.exists(CURRENT_SOURCE_FILE):
        try:
            with open(CURRENT_SOURCE_FILE, "r", encoding="utf-8") as f:
                src = f.read().strip()
                if src:
                    return src
        except Exception:
            pass
    db = load_sources_db()
    if db and len(db) > 0:
        return db[0].get("username")
    return ""

def set_current_source_username(username: str):
    try:
        with open(CURRENT_SOURCE_FILE, "w", encoding="utf-8") as f:
            f.write(username.strip())
    except Exception as e:
        print("Lỗi ghi current_source.txt:", e)

def get_source_by_identifier(ident: str) -> dict:
    ident = ident.strip().lstrip("@")
    sources = load_sources_db()
    for s in sources:
        if s.get("username", "").lower() == ident.lower() or s.get("uid", "") == ident:
            return s
    return None

# 4. REVENUECAT ALIAS & RESOLVE ENGINE (TỪ LOCKETGOLD)
def resolve_locket_user(input_str: str) -> dict:
    raw = input_str.strip()
    if not raw:
        return None

    # 1. Firebase JWT ID Token
    if raw.startswith("eyJ") or "." in raw:
        try:
            token_str = raw[7:].strip() if raw.lower().startswith("bearer ") else raw
            parts = token_str.split(".")
            if len(parts) >= 2:
                payload_b64 = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
                data = json.loads(base64.urlsafe_b64decode(payload_b64.encode()))
                uid = data.get("user_id") or data.get("sub") or data.get("uid")
                if uid and len(uid) >= 20:
                    return {"uid": uid[:28], "username": uid[:28], "avatar": ""}
        except Exception:
            pass

    # 2. Extract clean username / deep link
    clean_str = raw.lstrip("@")
    if "/" in clean_str or "http" in clean_str or "locket." in clean_str:
        target_url = clean_str if clean_str.startswith("http") else f"https://{clean_str.lstrip('/')}"
        match = re.search(r'locket\.cam/([A-Za-z0-9_.-]+)', target_url)
        if match:
            clean_str = match.group(1).split("?")[0]
        else:
            match_inv = re.search(r'invites/([A-Za-z0-9_-]{20,28})', target_url)
            if match_inv:
                uid = match_inv.group(1)[:28]
                return {"uid": uid, "username": uid, "avatar": ""}
            parts = [p for p in target_url.split("/") if p]
            if parts:
                clean_str = parts[-1].split("?")[0]

    # Nếu đã là UID 28 ký tự
    if re.match(r'^[A-Za-z0-9_-]{28}$', clean_str):
        return {"uid": clean_str, "username": clean_str, "avatar": ""}

    url = f"https://locket.cam/{clean_str}"
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        if not resp.ok:
            return None
        html = resp.text
        uid = None
        avatar = ""

        uid_match = re.search(r'firebasestorage\.googleapis\.com(?::443)?/v0/b/locket-img/o/users(?:%2F|/)([^%/]+)(?:%2F|/)', html)
        if uid_match:
            uid = uid_match.group(1)

        avatar_match = re.search(r'(https://firebasestorage\.googleapis\.com(?::443)?/v0/b/locket-img/o/users[^">\s]+profile_pic[^">\s]*)', html)
        if avatar_match:
            avatar = avatar_match.group(1).replace("&amp;", "&")

        if not uid:
            deeplink_match = re.search(r'invites(?:%2F|/)([A-Za-z0-9_-]{20,28})', html)
            if deeplink_match:
                uid = deeplink_match.group(1)[:28]

        if uid:
            return {"uid": uid, "username": clean_str, "avatar": avatar}
    except Exception as e:
        print("Lỗi resolve locket user:", e)
    return None

def fetch_revenuecat_status(uid: str) -> dict:
    url = f"https://api.revenuecat.com/v1/subscribers/{uid}"
    headers = {
        "Authorization": REVENUECAT_BEARER,
        "Content-Type": "application/json",
        "X-Platform": "iOS",
        "X-Is-Sandbox": "false",
        "X-Client-Bundle-ID": "com.locket.Locket",
        "User-Agent": "Locket/3 CFNetwork/3860.300.31 Darwin/25.2.0"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.ok:
            data = resp.json().get("subscriber", {})
            entitlements = data.get("entitlements", {})
            gold = entitlements.get("Gold") or entitlements.get("gold") or entitlements.get("locket_gold")
            is_gold = False
            expires_date = "Unknown"
            if gold:
                is_gold = True
                expires_date = gold.get("expires_date", "Unknown")
            elif data.get("subscriptions"):
                for s_key, s_val in data.get("subscriptions", {}).items():
                    if s_val.get("expires_date"):
                        is_gold = True
                        expires_date = s_val.get("expires_date")
                        break
            aliases = data.get("aliases", [])
            return {
                "success": True,
                "is_gold": is_gold,
                "expires_date": expires_date,
                "alias_count": len(aliases) if isinstance(aliases, list) else 0,
                "original_app_user_id": data.get("original_app_user_id", "")
            }
    except Exception as e:
        print("Lỗi fetch RevenueCat:", e)
    return {"success": False, "is_gold": False, "expires_date": "Unknown", "alias_count": 0}

def alias_subscriber_revenuecat(source_uid: str, dest_uid: str, package_code: str = "lifetime", custom_days: int = None, note: str = "", allowed_ip: str = "", ip_locked: bool = False) -> tuple:
    """
    Mock-only: Lưu dest_uid vào users_db nội bộ theo gói (1 tháng, 1 năm, vĩnh viễn).
    Không khóa cứng IP mặc định để tránh mất Gold khi đổi Wi-Fi / 4G.
    """
    try:
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        pkg_id, pkg_name, exp_str = compute_package_info(package_code, custom_days)
        with _USERS_DB_LOCK:
            db = load_users_db()
            users = db.setdefault("users", {})
            existing = users.get(dest_uid, {})
            dns_token = existing.get("dns_token") or uuid.uuid4().hex[:16]
            bound_ip = allowed_ip.strip() if allowed_ip else existing.get("bound_ip", "")
            updated = dict(existing)
            updated.update({
                "name": existing.get("name", f"User {dest_uid[:8]}"),
                "status": "active",
                "package_id": pkg_id,
                "package_name": pkg_name,
                "created_at": existing.get("created_at", now_str),
                "expires_at": exp_str,
                "last_seen": now_str,
                "last_ip": existing.get("last_ip", ""),
                "bound_ip": bound_ip,
                "ip_locked": bool(ip_locked),
                "dns_token": dns_token,
                "ai_credits": existing.get("ai_credits", 0),
                "created_by": existing.get("created_by") or "admin",
                "created_by_name": existing.get("created_by_name") or "Admin",
                "note": note or existing.get("note", "Admin kích hoạt Gold"),
            })
            updated.pop("cancelled_at", None)
            users[dest_uid] = updated
            save_users_db(db)
        print(f"✅ [MOCK ALIAS] UID '{dest_uid}' đã được kích hoạt {pkg_name} (Hạn: {exp_str})!")
        return True, "Kích hoạt Gold thành công!"
    except Exception as e:
        return False, f"Lỗi lưu Gold nội bộ: {e}"

# 5. QUẢN LÝ THIẾT BỊ NODNS (USERS DATABASE)
_USERS_DB_LOCK = threading.RLock()
_LAST_GOOD_USERS_DB = None

def load_users_db() -> dict:
    global _LAST_GOOD_USERS_DB
    with _USERS_DB_LOCK:
        if os.path.exists(USERS_DB_FILE):
            for attempt in range(3):
                try:
                    with open(USERS_DB_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        data.setdefault("config", {}).setdefault("mode", "whitelist_only")
                        data.setdefault("users", {})
                        _LAST_GOOD_USERS_DB = copy.deepcopy(data)
                        return data
                except Exception as e:
                    if attempt < 2:
                        time.sleep(0.02)
                    else:
                        print(f"⚠️ [USERS DB READ ERR] Giữ nguyên dữ liệu hiện có, không ghi đè file: {e}")
            if isinstance(_LAST_GOOD_USERS_DB, dict):
                return copy.deepcopy(_LAST_GOOD_USERS_DB)
            return {
                "config": {
                    "mode": "whitelist_only"
                },
                "users": {}
            }
        default_db = {
            "config": {
                "mode": "whitelist_only"
            },
            "users": {}
        }
        save_users_db(default_db)
        return default_db

def save_users_db(db: dict):
    global _LAST_GOOD_USERS_DB
    with _USERS_DB_LOCK:
        tmp_path = None
        try:
            db_dir = os.path.dirname(USERS_DB_FILE) or BASE_DIR
            os.makedirs(db_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=db_dir,
                prefix=".users_db_",
                suffix=".tmp",
                delete=False
            ) as tf:
                tmp_path = tf.name
                json.dump(db, tf, ensure_ascii=False, indent=2)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, USERS_DB_FILE)
            _LAST_GOOD_USERS_DB = copy.deepcopy(db)
        except Exception as e:
            print("Lỗi lưu users_db.json:", e)
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

def load_ctv_db() -> dict:
    if os.path.exists(CTV_DB_FILE):
        try:
            with open(CTV_DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"admin_ids": [], "ctvs": {}}

def save_ctv_db(db: dict):
    try:
        with open(CTV_DB_FILE, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("Lỗi lưu ctv_db.json:", e)

def parse_datetime_safe(date_str: str):
    if not date_str or not isinstance(date_str, str) or date_str.startswith("9999"):
        return None
    s = date_str.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(s, fmt)
            return dt.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            pass
    try:
        iso_s = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.datetime.fromisoformat(iso_s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        return None

def compute_package_info(package_code: str = "lifetime", custom_days: int = None) -> tuple[str, str, str]:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    code = (package_code or "lifetime").strip().lower()
    if code in ("1m", "1month", "30d"):
        exp = (now_utc + datetime.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return "1m", "Gói 1 Tháng", exp
    if code in ("3m", "3months", "90d"):
        exp = (now_utc + datetime.timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return "3m", "Gói 3 Tháng", exp
    if code in ("6m", "6months", "180d"):
        exp = (now_utc + datetime.timedelta(days=180)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return "6m", "Gói 6 Tháng", exp
    if code in ("1y", "1year", "365d", "annual"):
        exp = (now_utc + datetime.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return "1y", "Gói 1 Năm", exp
    if code == "custom" and custom_days:
        days = max(1, int(custom_days))
        exp = (now_utc + datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return "custom", f"Gói {days} Ngày", exp
    return "lifetime", "Gói Vĩnh Viễn", "9999-09-09T09:09:09Z"

def _cancel_expired_user_record(uid: str, u: dict, now_utc: datetime.datetime):
    u["status"] = "expired"
    u["package_id"] = "none"
    u["cancelled_at"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    pkg = (u.get("package_name") or "Gói Gold").strip()
    if "Hết hạn" not in pkg:
        u["package_name"] = f"{pkg} (Đã hủy - Hết hạn)"
    for tok in [t for t, s in list(USER_FRAME_SESSIONS.items()) if s.get("uid") == uid]:
        USER_FRAME_SESSIONS.pop(tok, None)
    for tok in [t for t, s in list(USER_CAPTION_SESSIONS.items()) if s.get("uid") == uid]:
        USER_CAPTION_SESSIONS.pop(tok, None)

def expire_overdue_users() -> int:
    """Quét và tự động hủy các gói Gold đã hết hạn."""
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.get("users", {})
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        changed = 0
        for uid, u in users.items():
            if u.get("status") == "active":
                exp_dt = parse_datetime_safe(u.get("expires_at", ""))
                if exp_dt and now_utc > exp_dt:
                    _cancel_expired_user_record(uid, u, now_utc)
                    changed += 1
                    print(f"⏰ [AUTO CANCEL] Đã tự động hủy gói Gold của '{uid}' (hết hạn {u.get('expires_at')})")
        if changed:
            save_users_db(db)
        return changed

CLIENT_IP_TO_UID = {}

def _get_client_ip(request: Request | None) -> str:
    if not request or not request.client:
        return ""
    host = (request.client.host or "").strip()
    if host in ("127.0.0.1", "::1", "localhost") or host.startswith(("172.17.", "172.18.", "10.")):
        cf_ip = (request.headers.get("cf-connecting-ip") or "").strip()
        if cf_ip:
            return cf_ip
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            return xff.split(",")[0].strip()
    return host

def _is_real_locket_uid(uid: str) -> bool:
    if not uid or not isinstance(uid, str):
        return False
    u = uid.strip()
    if len(u) < 6:
        return False
    if u.lower() in ("identify", "default_user", "null", "none", "anonymous", "undefined"):
        return False
    if u.startswith("$") or "/" in u or " " in u:
        return False
    return True

def _extract_uid_from_auth_header(request: Request | None) -> str:
    if not request:
        return ""
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if not auth_hdr:
        return ""
    token_str = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else auth_hdr
    if token_str.startswith("eyJ") and "." in token_str:
        try:
            parts = token_str.split(".")
            if len(parts) >= 2:
                payload_b64 = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
                data = json.loads(base64.urlsafe_b64decode(payload_b64.encode()))
                uid = (data.get("user_id") or data.get("sub") or data.get("uid") or "").strip()
                if _is_real_locket_uid(uid):
                    return uid
        except Exception:
            pass
    return ""

def _format_user_expiry_iso(exp_str: str, exp_dt: datetime.datetime | None) -> str:
    if exp_dt:
        return exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not exp_str or str(exp_str).startswith("9999"):
        return "9999-09-09T09:09:09Z"
    return "9999-09-09T09:09:09Z"

def check_and_update_user(uid: str, client_ip: str = "") -> tuple[bool, str]:
    uid = (uid or "").strip()
    if not uid:
        return (False, "empty_uid")

    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.setdefault("users", {})
        mode = db.get("config", {}).get("mode", "whitelist_only")
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

        # Không ghi đè CLIENT_IP_TO_UID bằng $RCAnonymousID hoặc định danh tạm
        if not _is_real_locket_uid(uid):
            mapped_uid = CLIENT_IP_TO_UID.get(client_ip, "") if client_ip else ""
            if mapped_uid and _is_real_locket_uid(mapped_uid) and mapped_uid in users:
                u_mapped = users[mapped_uid]
                exp_str_m = u_mapped.get("expires_at", "9999-09-09T09:09:09Z")
                exp_dt_m = parse_datetime_safe(exp_str_m)
                if exp_dt_m and now_utc > exp_dt_m:
                    if u_mapped.get("status") == "active":
                        _cancel_expired_user_record(mapped_uid, u_mapped, now_utc)
                        save_users_db(db)
                    return (False, exp_str_m)
                if u_mapped.get("status") == "active":
                    return (True, _format_user_expiry_iso(exp_str_m, exp_dt_m))
                return (False, "blocked_or_expired")

            if client_ip:
                for u_id, u_info in users.items():
                    if u_info.get("status") == "active" and (u_info.get("last_ip") == client_ip or u_info.get("bound_ip") == client_ip):
                        exp_dt_f = parse_datetime_safe(u_info.get("expires_at", ""))
                        if exp_dt_f and now_utc > exp_dt_f:
                            continue
                        CLIENT_IP_TO_UID[client_ip] = u_id
                        return (True, _format_user_expiry_iso(u_info.get("expires_at", ""), exp_dt_f))

            if mode == "all_active" and not is_ip_blocked(client_ip):
                return (True, "9999-09-09T09:09:09Z")
            return (False, "anonymous_not_approved")

        if client_ip:
            CLIENT_IP_TO_UID[client_ip] = uid

        if uid not in users:
            if mode == "all_active":
                if re.fullmatch(r'[A-Za-z0-9_-]{16,40}', uid):
                    users[uid] = {
                        "name": f"User {uid[:8]}",
                        "status": "active",
                        "package_id": "lifetime",
                        "package_name": "Locket Gold (Auto)",
                        "created_at": now_str,
                        "expires_at": "9999-09-09T09:09:09Z",
                        "last_seen": now_str,
                        "last_ip": client_ip,
                        "bound_ip": "",
                        "ip_locked": False,
                        "dns_token": uuid.uuid4().hex[:16],
                        "note": "Tự động kích hoạt ở chế độ All Active"
                    }
                    save_users_db(db)
                    print(f"✨ [ALL ACTIVE AUTO] Tự động kích hoạt Gold cho '{uid}' (IP: {client_ip})")
                return (True, "9999-09-09T09:09:09Z")

            print(f"🚫 [CHƯA DUYỆT] Thiết bị lạ '{uid}' (IP: {client_ip}) chưa được Admin cho phép -> Không tự ghi nhận!")
            return (False, "not_approved")

        user = users[uid]
        need_save = False

        if not user.get("dns_token"):
            user["dns_token"] = uuid.uuid4().hex[:16]
            need_save = True

        if client_ip and user.get("last_ip") != client_ip:
            user["last_ip"] = client_ip
            need_save = True

        last_seen_dt = parse_datetime_safe(user.get("last_seen", ""))
        if not last_seen_dt or (now_utc - last_seen_dt).total_seconds() >= 60:
            user["last_seen"] = now_str
            need_save = True

        exp_str = user.get("expires_at", "9999-09-09T09:09:09Z")
        exp_dt = parse_datetime_safe(exp_str)

        # Kiểm tra tự động hủy gói khi hết hạn
        if exp_dt and now_utc > exp_dt:
            if user.get("status") == "active":
                print(f"⏰ [HẾT HẠN] User '{uid}' đã hết hạn vào {exp_str} -> Tự động hủy gói Gold!")
                _cancel_expired_user_record(uid, user, now_utc)
                need_save = True
            if need_save:
                save_users_db(db)
            return (False, exp_str)

        cur_status = user.get("status", "blocked")
        if cur_status != "active":
            if need_save:
                save_users_db(db)
            return (False, "blocked_or_expired")

        # Chỉ khóa IP nếu bật strict_ip_lock tường minh (không khóa khi đổi Wi-Fi / 4G thông thường)
        if user.get("strict_ip_lock", False) and client_ip:
            bound_ip = (user.get("bound_ip") or "").strip()
            if bound_ip and bound_ip != client_ip:
                print(f"🚫 [STRICT IP MISMATCH] User '{uid}' khóa IP {bound_ip}, từ chối IP {client_ip}!")
                if need_save:
                    save_users_db(db)
                return (False, "ip_mismatch")

        if need_save:
            save_users_db(db)
        return (True, _format_user_expiry_iso(exp_str, exp_dt))

def is_ip_blocked(client_ip: str) -> bool:
    """
    Kiểm tra xem client_ip hiện tại có đang gắn với tài khoản bị khóa/hết hạn hay không.
    Không đối chiếu IP lịch sử của user khác để tránh khóa nhầm khi dùng chung Wi-Fi / CGNAT 4G.
    """
    if not client_ip:
        return False

    uid = CLIENT_IP_TO_UID.get(client_ip)
    if not uid or not _is_real_locket_uid(uid):
        return False

    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.get("users", {})
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        u = users.get(uid)
        if not u:
            return False
        if u.get("status") in ("blocked", "expired", "none"):
            return True
        exp_dt = parse_datetime_safe(u.get("expires_at", ""))
        if exp_dt and now_utc > exp_dt:
            return True
        return False

async def forward_to_real_server(request: Request, real_base_url: str):
    """
    Chuyển tiếp nguyên vẹn request sang server thật của RevenueCat hoặc Firebase
    để Locket thật tự kiểm tra và hạ quyền thực tế khi tài khoản bị khóa/hủy.
    """
    client_ip = request.client.host if request.client else ""
    target_url = f"{real_base_url}{request.url.path}"
    if request.url.query:
        target_url += f"?{request.url.query}"

    headers = {}
    for k, v in request.headers.items():
        if k.lower() not in ("host", "content-length", "transfer-encoding", "connection", "if-none-match", "if-modified-since"):
            headers[k] = v

    body = await request.body()
    print(f"⏩ [PROXY SERVER THẬT] Client {client_ip} -> {target_url}")

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, verify=True) as client:
            resp = await client.request(
                method=request.method,
                url=target_url,
                headers=headers,
                content=body
            )
            excluded_headers = {"content-encoding", "content-length", "transfer-encoding", "connection", "etag", "expires", "alt-svc", "alt-used"}
            resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in excluded_headers}
            resp_headers["cache-control"] = "no-cache, no-store, must-revalidate, max-age=0"
            resp_headers["alt-svc"] = "clear"
            return Response(
                content=resp.content,
                status_code=resp.status_code,
                headers=resp_headers,
                media_type=resp.headers.get("content-type")
            )
    except Exception as e:
        print(f"❌ [LỖI FORWARD SERVER THẬT] {target_url}: {e}")
        return None

# 6. REVENUECAT MOCK PAYLOADS (CHO NODNS PROFILE)
def get_mock_free_subscriber(uid: str) -> dict:
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_ms = int(time.time() * 1000)
    return {
        "request_date": now_str,
        "request_date_ms": now_ms,
        "subscriber": {
            "entitlements": {},
            "first_seen": "2024-01-01T00:00:00Z",
            "last_seen": now_str,
            "management_url": None,
            "non_subscriptions": {},
            "original_app_user_id": uid if uid else "$RCAnonymousID:8f12a34b5c6d7e8f",
            "original_application_version": "1.0",
            "original_purchase_date": None,
            "other_purchases": {},
            "subscriptions": {}
        }
    }

def get_mock_gold_subscriber(uid: str, expires_date: str = "9999-09-09T09:09:09Z") -> dict:
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_ms = int(time.time() * 1000)
    exp_dt = parse_datetime_safe(str(expires_date or ""))
    if exp_dt:
        expires_date = exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        expires_date = "9999-09-09T09:09:09Z"
    
    fake_subscription = {
        "auto_resume_date": None,
        "billing_issues_detected_at": None,
        "display_name": "locket_1600_1y",
        "expires_date": expires_date,
        "grace_period_expires_date": None,
        "is_sandbox": False,
        "management_url": "https://apps.apple.com/account/subscriptions",
        "original_purchase_date": "2024-01-01T00:00:00Z",
        "ownership_type": "PURCHASED",
        "period_type": "normal",
        "product_plan_identifier": None,
        "purchase_date": "2024-01-01T00:00:00Z",
        "refunded_at": None,
        "store": "app_store",
        "unsubscribe_detected_at": None
    }

    fake_entitlement = {
        "expires_date": expires_date,
        "grace_period_expires_date": None,
        "product_identifier": "locket_1600_1y",
        "purchase_date": "2024-01-01T00:00:00Z"
    }

    return {
        "request_date": now_str,
        "request_date_ms": now_ms,
        "subscriber": {
            "entitlements": {
                "Gold": fake_entitlement,
                "gold": fake_entitlement
            },
            "first_seen": "2024-01-01T00:00:00Z",
            "last_seen": now_str,
            "management_url": "https://apps.apple.com/account/subscriptions",
            "non_subscriptions": {},
            "original_app_user_id": uid if uid else "$RCAnonymousID:8f12a34b5c6d7e8f",
            "original_application_version": "1.0",
            "original_purchase_date": "2024-01-01T00:00:00Z",
            "other_purchases": {},
            "subscriptions": {
                "locket_gold_annual": fake_subscription,
                "locket_1600_1y": fake_subscription,
                "locket_3600_1y": fake_subscription,
                "locket_199_1m": fake_subscription,
                "locket_199_1m_only": fake_subscription,
                "locket_399_1m": fake_subscription,
                "locket_399_1m_only": fake_subscription
            },
            "aliases": [uid] if uid else [],
            "app_user_id": uid if uid else ""
        }
    }

# 7. REVENUECAT MOCK ENDPOINTS CHO NODNS
@app.post("/v1/subscribers/identify")
async def identify_subscriber(request: Request):
    client_ip = _get_client_ip(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    new_uid = str(body.get("new_app_user_id") or "").strip()
    old_uid = str(body.get("app_user_id") or "").strip()
    uid = new_uid if _is_real_locket_uid(new_uid) else (old_uid or new_uid)

    is_allowed, exp_date = check_and_update_user(uid, client_ip)
    if is_allowed:
        print(f"🎯 [MOCK REVENUECAT IDENTIFY] '{old_uid}' -> '{uid}' (IP: {client_ip}, Hạn: {exp_date}) -> Trả về Gold Active!")
        return get_mock_gold_subscriber(uid, exp_date)
    print(f"🚫 [REVENUECAT IDENTIFY] User '{uid}' (IP: {client_ip}) -> Chuyển tiếp sang RevenueCat THẬT!")
    real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
    if real_resp is not None:
        return real_resp
    return get_mock_free_subscriber(uid)

@app.get("/v1/subscribers/{uid}")
@app.post("/v1/subscribers/{uid}")
async def get_subscriber(uid: str, request: Request):
    client_ip = _get_client_ip(request)
    is_allowed, exp_date = check_and_update_user(uid, client_ip)
    if is_allowed:
        print(f"🎯 [MOCK REVENUECAT] User '{uid}' (IP: {client_ip}) (Hạn: {exp_date}) -> Trả về Gold Active!")
        return get_mock_gold_subscriber(uid, exp_date)
    else:
        print(f"🚫 [REVENUECAT] User '{uid}' (IP: {client_ip}) [BỊ KHÓA/HẾT HẠN] -> Hủy chặn, chuyển tiếp sang RevenueCat THẬT!")
        real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
        if real_resp is not None:
            return real_resp
        return get_mock_free_subscriber(uid)

@app.post("/v1/receipts")
async def post_receipts(request: Request):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
        uid = str(body.get("app_user_id") or body.get("new_app_user_id") or "").strip() or "default_user"
    except Exception:
        uid = "default_user"
    
    client_ip = _get_client_ip(request)
    is_allowed, exp_date = check_and_update_user(uid, client_ip)
    if is_allowed:
        print(f"🎯 [MOCK REVENUECAT] Receipt verification for '{uid}' (IP: {client_ip}) -> Kích hoạt Gold thành công!")
        return get_mock_gold_subscriber(uid, exp_date)
    else:
        print(f"🚫 [REVENUECAT RECEIPTS] User '{uid}' (IP: {client_ip}) [BỊ KHÓA] -> Chuyển tiếp sang RevenueCat THẬT!")
        real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
        if real_resp is not None:
            return real_resp
        return get_mock_free_subscriber(uid)

@app.get("/v1/subscribers/{uid}/offerings")
@app.post("/v1/subscribers/{uid}/offerings")
async def get_offerings(uid: str, request: Request = None):
    client_ip = _get_client_ip(request)
    is_allowed, _ = check_and_update_user(uid, client_ip)
    if not is_allowed and request:
        real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
        if real_resp is not None:
            return real_resp
    return {
        "current_offering_id": "default",
        "offerings": [
            {
                "description": "Locket Gold Default Offering",
                "identifier": "default",
                "packages": [
                    {
                        "identifier": "$rc_annual",
                        "platform_product_identifier": "locket_1600_1y"
                    },
                    {
                        "identifier": "$rc_monthly",
                        "platform_product_identifier": "locket_199_1m"
                    }
                ]
            }
        ]
    }

@app.get("/v1/subscribers/{uid}/targeting/app")
@app.get("/v1/subscribers/{uid}/targeting")
@app.post("/v1/subscribers/{uid}/targeting/app")
@app.post("/v1/subscribers/{uid}/targeting")
async def get_targeting(uid: str, request: Request = None):
    if request:
        client_ip = _get_client_ip(request)
        if is_ip_blocked(client_ip):
            real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
            if real_resp is not None:
                return real_resp
    return {"targeting": {"rules": []}}

@app.api_route("/v1/config/app", methods=["GET", "POST"])
async def get_config_app(request: Request):
    client_ip = _get_client_ip(request)
    if is_ip_blocked(client_ip):
        real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
        if real_resp is not None:
            return real_resp
    return {
        "currency": "USD",
        "dangerously_allow_anonymous_users": True,
        "default_offering_id": "default",
        "has_subscribers": True
    }

@app.api_route("/v1/events", methods=["GET", "POST"])
@app.api_route("/v1/diagnostics", methods=["GET", "POST"])
async def rc_events_ok(request: Request):
    return {"status": "ok"}

@app.api_route("/v1/subscribers/{uid}/{subpath:path}", methods=["GET", "POST", "PUT"])
async def catch_all_subscriber_subpath(uid: str, subpath: str, request: Request):
    client_ip = _get_client_ip(request)
    print(f"🎯 [REVENUECAT SUBPATH] {request.method} /v1/subscribers/{uid}/{subpath} (IP: {client_ip})")
    target_uid = uid
    if subpath.strip("/").lower() in ("alias", "identify"):
        try:
            body = await request.json()
            if isinstance(body, dict):
                cand = str(body.get("new_app_user_id") or body.get("app_user_id") or "").strip()
                if _is_real_locket_uid(cand):
                    target_uid = cand
        except Exception:
            pass
    is_allowed, exp_date = check_and_update_user(target_uid, client_ip)
    if is_allowed:
        return get_mock_gold_subscriber(target_uid, exp_date)
    real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
    if real_resp is not None:
        return real_resp
    return get_mock_free_subscriber(target_uid)

@app.get("/v1/product_entitlement_mapping")
async def get_mapping(request: Request):
    client_ip = _get_client_ip(request)
    if is_ip_blocked(client_ip):
        real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
        if real_resp is not None:
            return real_resp
    return {
        "product_entitlement_mapping": {
            "locket_1600_1y": {"entitlements": ["Gold"], "product_identifier": "locket_1600_1y"},
            "locket_3600_1y": {"entitlements": ["Gold"], "product_identifier": "locket_3600_1y"},
            "locket_gold_annual": {"entitlements": ["Gold"], "product_identifier": "locket_gold_annual"},
            "locket_199_1m": {"entitlements": ["Gold"], "product_identifier": "locket_199_1m"},
            "locket_199_1m_only": {"entitlements": ["Gold"], "product_identifier": "locket_199_1m_only"},
            "locket_399_1m": {"entitlements": ["Gold"], "product_identifier": "locket_399_1m"},
            "locket_399_1m_only": {"entitlements": ["Gold"], "product_identifier": "locket_399_1m_only"},
        }
    }

@app.post("/v1/subscribers/{uid}/attributes")
async def update_attributes(uid: str, request: Request = None):
    client_ip = _get_client_ip(request)
    is_allowed, exp_date = check_and_update_user(uid, client_ip)
    if is_allowed:
        return get_mock_gold_subscriber(uid, exp_date)
    if request:
        real_resp = await forward_to_real_server(request, "https://api.revenuecat.com")
        if real_resp is not None:
            return real_resp
    return get_mock_free_subscriber(uid)

# 8. API QUẢN TRỊ ADMIN - TÍCH HỢP ĐẦY ĐỦ NÂNG CẤP GOLD VÀ NGUỒN GOLD
@app.get("/api/admin/sources")
async def api_get_sources():
    sources = load_sources_db()
    current = get_current_source_username()
    for s in sources:
        s["is_active"] = (s.get("username", "").lower() == current.lower())
    return {"sources": sources, "current_source": current}

@app.post("/api/admin/sources/set-active")
async def api_set_active_source(request: Request):
    body = await request.json()
    username = body.get("username", "").strip()
    if not username:
        raise HTTPException(status_code=400, detail="Thiếu username")
    set_current_source_username(username)
    return {"success": True, "message": f"Đã chọn @{username} làm Nguồn Gold chính!"}

@app.post("/api/admin/sources/add")
async def api_add_source(request: Request):
    body = await request.json()
    username_or_link = body.get("username", "").strip()
    used_slots = int(body.get("used_slots", 0))

    if not username_or_link:
        raise HTTPException(status_code=400, detail="Vui lòng nhập Username hoặc Link Locket!")

    resolved = resolve_locket_user(username_or_link)
    if not resolved or not resolved.get("uid"):
        raise HTTPException(status_code=400, detail=f"Không tìm thấy UID cho '{username_or_link}'")

    uid = resolved["uid"]
    disp_username = resolved.get("username") or username_or_link
    avatar = resolved.get("avatar", "")

    # Bỏ kiểm tra RevenueCat thật — dùng mock nội bộ hoàn toàn
    # rc = fetch_revenuecat_status(uid)
    # if not rc.get("is_gold"):
    #     raise HTTPException(status_code=400, detail=f"Tài khoản @{disp_username} KHÔNG CÓ Gold hoặc đã hết hạn trên RevenueCat!")

    db_sources = load_sources_db()
    db_sources = [s for s in db_sources if s.get("username", "").lower() != disp_username.lower() and s.get("uid") != uid]

    new_source = {
        "uid": uid,
        "username": disp_username,
        "gold": True,
        "product": "locket_gold_annual",
        "expiry": "9999-09-09T09:09:09Z",
        "used_slots": used_slots,
        "alias_count": used_slots,
        "has_slot": used_slots < 50,
        "slot": f"🟢 CÒN SLOT ({used_slots}/50)" if used_slots < 50 else f"🔴 HẾT SLOT ({used_slots}/50)",
        "avatar": avatar,
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    db_sources.insert(0, new_source)
    save_sources_db(db_sources)
    set_current_source_username(disp_username)

    return {"success": True, "message": f"Đã thêm @{disp_username} làm Nguồn chính thành công!", "source": new_source}

@app.post("/api/admin/sources/delete")
async def api_delete_source(request: Request):
    body = await request.json()
    username = body.get("username", "").strip()
    db_sources = load_sources_db()
    db_sources = [s for s in db_sources if s.get("username", "").lower() != username.lower()]
    save_sources_db(db_sources)

    current = get_current_source_username()
    if current.lower() == username.lower():
        new_cur = db_sources[0]["username"] if db_sources else ""
        set_current_source_username(new_cur)
    return {"success": True, "message": f"Đã xóa Nguồn Gold @{username}!"}


ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "TuQuangNam04092007@")
ADMIN_SESSION_TOKEN = hashlib.sha256(f"{ADMIN_PASSWORD}_SECRET_SESSION_LOCKET_STUDIO".encode()).hexdigest()

def is_admin_authenticated(request: Request) -> bool:
    """Kiểm tra xác thực quyền Admin qua Session Cookie, Header hoặc Loopback IP."""
    try:
        # Cho phép loopback nội bộ (bot.py chạy cùng máy chủ VPS)
        client_host = request.client.host if request.client else ""
        if client_host in ("127.0.0.1", "::1", "localhost", "testclient"):
            return True

        # 1. Cookie
        session_cookie = request.cookies.get("admin_session")
        if session_cookie and session_cookie == ADMIN_SESSION_TOKEN:
            return True

        # 2. Authorization Header
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            if token in (ADMIN_SESSION_TOKEN, ADMIN_PASSWORD):
                return True

        # 3. Custom Header
        if request.headers.get("x-admin-token") == ADMIN_SESSION_TOKEN:
            return True
        if request.headers.get("x-admin-password") == ADMIN_PASSWORD:
            return True
    except Exception:
        pass
    return False

@app.post("/api/admin/login")
async def api_admin_login(request: Request, response: Response):
    """Xác thực mật khẩu Admin để cấp Session Cookie và Token truy cập."""
    try:
        body = await request.json()
        password = str(body.get("password", "")).strip()
        if password == ADMIN_PASSWORD:
            response.set_cookie(
                key="admin_session",
                value=ADMIN_SESSION_TOKEN,
                max_age=7 * 86400,
                httponly=False,
                samesite="lax",
                path="/"
            )
            return {"success": True, "token": ADMIN_SESSION_TOKEN, "message": "Đăng nhập thành công!"}
        return JSONResponse(status_code=401, content={"success": False, "error": "Mật khẩu Admin không chính xác!"})
    except Exception as e:
        return JSONResponse(status_code=400, content={"success": False, "error": f"Lỗi: {str(e)}"})

@app.get("/api/admin/auth-check")
async def api_admin_auth_check(request: Request):
    """Kiểm tra trạng thái xác thực của Admin."""
    if is_admin_authenticated(request):
        return {"authenticated": True}
    return JSONResponse(status_code=401, content={"authenticated": False})

@app.post("/api/admin/logout")
async def api_admin_logout(response: Response):
    """Đăng xuất khỏi hệ thống quản trị, xóa cookie."""
    response.delete_cookie("admin_session", path="/")
    return {"success": True, "message": "Đã đăng xuất!"}

@app.get("/api/admin/stats")
async def api_get_stats(request: Request):
    expire_overdue_users()
    db = load_users_db()
    users = db.get("users", {})
    ctv_db = load_ctv_db() if "load_ctv_db" in globals() else {"ctvs": {}}
    ctvs = ctv_db.get("ctvs", {})
    now_utc = datetime.datetime.now(datetime.timezone.utc)

    total = len(users)
    active = 0
    blocked = 0
    expired = 0
    by_admin = 0
    by_ctv = 0
    ctv_user_counts = {}

    for uid, u in users.items():
        st = u.get("status", "active")
        exp_dt = parse_datetime_safe(u.get("expires_at", "")) if "parse_datetime_safe" in globals() else None
        is_exp = exp_dt and now_utc > exp_dt

        if is_exp or st == "expired":
            expired += 1
        elif st == "blocked":
            blocked += 1
        else:
            active += 1

        c_by = str(u.get("created_by") or "").strip().lower()
        c_name = u.get("created_by_name", "")
        if c_by in ("admin", "") or c_name == "Admin":
            by_admin += 1
        else:
            by_ctv += 1
            cid_str = str(u.get("created_by"))
            disp_ctv = c_name or (ctvs.get(cid_str, {}).get("name") if cid_str in ctvs else f"CTV {cid_str}")
            if cid_str not in ctv_user_counts:
                ctv_user_counts[cid_str] = {"name": disp_ctv, "count": 0}
            ctv_user_counts[cid_str]["count"] += 1

    return {
        "total": total,
        "active": active,
        "blocked": blocked,
        "expired": expired,
        "by_admin": by_admin,
        "by_ctv": by_ctv,
        "mode": db.get("config", {}).get("mode", "all_active"),
        "top_ctvs": sorted(ctv_user_counts.values(), key=lambda x: x["count"], reverse=True)[:5]
    }

@app.get("/api/admin/ctvs")
async def api_get_ctvs(request: Request):
    ctv_db = load_ctv_db() if "load_ctv_db" in globals() else {"ctvs": {}, "admin_ids": []}
    users_db = load_users_db()
    users = users_db.get("users", {})
    ctvs = ctv_db.get("ctvs", {})

    ctv_counts = {}
    for uid, u in users.items():
        c_id = str(u.get("created_by") or "")
        if c_id and c_id.lower() != "admin":
            ctv_counts[c_id] = ctv_counts.get(c_id, 0) + 1

    result = []
    for cid, cinfo in ctvs.items():
        result.append({
            "id": cid,
            "name": cinfo.get("name", "Không tên"),
            "username": cinfo.get("username", ""),
            "points": cinfo.get("points", 0),
            "total_spent": cinfo.get("total_spent", 0),
            "is_admin": cinfo.get("is_admin", False),
            "created_at": cinfo.get("created_at", ""),
            "users_count": ctv_counts.get(str(cid), 0)
        })

    result.sort(key=lambda x: (x["users_count"], x["points"]), reverse=True)
    return {"ctvs": result, "admin_ids": ctv_db.get("admin_ids", [])}

@app.get("/api/admin/export-users")
async def api_export_users(request: Request):
    if os.path.exists(USERS_DB_FILE):
        return FileResponse(
            path=USERS_DB_FILE,
            filename=f"users_db_{datetime.date.today().isoformat()}.json",
            media_type="application/json"
        )
    return JSONResponse(status_code=404, content={"detail": "Chưa có file users_db.json"})

@app.post("/api/admin/users/update")
async def api_update_user(request: Request):
    body = await request.json()
    uid = body.get("uid", "").strip()
    if not uid:
        raise HTTPException(status_code=400, detail="Thiếu UID")
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.get("users", {})
        if uid not in users:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng")
        u = users[uid]
        for k in ["name", "status", "package_id", "package_name", "expires_at", "note", "avatar", "frame", "bound_ip", "ip_locked"]:
            if k in body and body[k] is not None:
                u[k] = body[k]
        if "ai_credits" in body and body["ai_credits"] is not None:
            try:
                u["ai_credits"] = max(0, int(body["ai_credits"]))
            except Exception:
                pass
        if "expires_at" in body and body["expires_at"] is not None:
            exp_dt = parse_datetime_safe(str(body["expires_at"]))
            now_utc = datetime.datetime.now(datetime.timezone.utc)
            if exp_dt is None or exp_dt > now_utc:
                if u.get("status") == "expired":
                    u["status"] = "active"
                u.pop("cancelled_at", None)
            else:
                _cancel_expired_user_record(uid, u, now_utc)
        save_users_db(db)
        return {"success": True, "user": u}

@app.get("/api/admin/config/kira")
@app.get("/api/admin/config/gemini")
async def api_get_kira_config(request: Request):
    key = ""
    try:
        from kira_token_manager import kira_token_mgr
        key = kira_token_mgr.get_active_token()
        tokens_count = len(kira_token_mgr.get_all_tokens())
    except Exception:
        db = load_users_db()
        cfg = db.get("config", {})
        key = cfg.get("kira_api_key") or cfg.get("gemini_api_key") or getattr(gemini_filter, "KIRA_API_KEY", "")
        tokens_count = 1 if key else 0

    return {
        "status": "success",
        "has_key": bool(key),
        "key_preview": f"{key[:8]}...{key[-4:]}" if len(key) > 12 else ("Configured" if key else ""),
        "tokens_count": tokens_count,
        "enabled": True,
        "model": "kira-2.5-image",
        "filters_count": len(getattr(gemini_filter, "LOCKET_FILTER_PROMPTS", {})) if "gemini_filter" in globals() else 0
    }

@app.post("/api/admin/config/kira")
@app.post("/api/admin/config/gemini")
async def api_set_kira_config(request: Request):
    body = await request.json()
    key = (body.get("kira_api_key") or body.get("gemini_api_key") or "").strip()
    try:
        from kira_token_manager import kira_token_mgr
        if key:
            kira_token_mgr.add_tokens(key)
    except Exception:
        pass
    db = load_users_db()
    cfg = db.setdefault("config", {})
    if key:
        cfg["kira_api_key"] = key
        if "gemini_filter" in globals() and hasattr(gemini_filter, "KIRA_API_KEY"):
            gemini_filter.KIRA_API_KEY = key
    save_users_db(db)
    return {"status": "success", "message": "Đã lưu API Key Kira AI thành công!"}

@app.post("/api/admin/test-kira")
@app.post("/api/admin/test-gemini")
async def api_test_kira(request: Request):
    body = await request.json()
    test_key = (body.get("kira_api_key") or body.get("gemini_api_key") or getattr(gemini_filter, "KIRA_API_KEY", "")).strip()
    try:
        async with httpx.AsyncClient(timeout=8.0) as cl:
            r = await cl.get(
                "https://kiraai.vn/api/v1/models",
                headers={"Authorization": f"Bearer {test_key}"}
            )
            if r.status_code == 200:
                data = r.json()
                total_models = len(data.get("data", []))
                return {
                    "status": "success",
                    "message": f"Kết nối Kira AI thành công! Token hợp lệ ({total_models} models)."
                }
            return {"status": "error", "message": f"Kira AI trả về lỗi HTTP {r.status_code}: {r.text[:200]}"}
    except Exception as e:
        return {"status": "error", "message": f"Lỗi kết nối Kira AI: {str(e)}"}

@app.post("/api/admin/upgrade-gold")
async def api_upgrade_gold(request: Request):
    body = await request.json()
    target = body.get("target", "").strip()
    package_code = (body.get("package") or "lifetime").strip()
    custom_days = body.get("days")
    note = (body.get("note") or "").strip()
    allowed_ip = (body.get("allowed_ip") or body.get("bound_ip") or "").strip()
    ip_locked = body.get("ip_locked", False)

    if not target:
        raise HTTPException(status_code=400, detail="Vui lòng nhập Link mời hoặc Username cần nâng cấp!")

    resolved = resolve_locket_user(target)
    if not resolved or not resolved.get("uid"):
        raise HTTPException(status_code=400, detail=f"Không thể tìm thấy tài khoản Locket cho '{target}'")

    dest_uid = resolved["uid"]
    dest_username = resolved.get("username") or target
    dest_avatar = resolved.get("avatar", "")

    # Kích hoạt Gold nội bộ theo gói (1 tháng, 1 năm, vĩnh viễn)
    ok, msg = alias_subscriber_revenuecat(
        "internal_mock_source",
        dest_uid,
        package_code=package_code,
        custom_days=custom_days,
        note=note,
        allowed_ip=allowed_ip,
        ip_locked=bool(ip_locked)
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)

    with _USERS_DB_LOCK:
        db = load_users_db()
        u_saved = db.get("users", {}).get(dest_uid, {})
        if dest_username and u_saved.get("name", "").startswith("User "):
            u_saved["name"] = dest_username
        if dest_avatar:
            u_saved["avatar"] = dest_avatar
        save_users_db(db)

    return {
        "success": True,
        "message": f"🎉 Nâng cấp Gold thành công cho @{dest_username}!",
        "user": {
            "username": dest_username,
            "uid": dest_uid,
            "avatar": dest_avatar,
            "package_id": u_saved.get("package_id", package_code),
            "package_name": u_saved.get("package_name", "Gói Vĩnh Viễn"),
            "expires_at": u_saved.get("expires_at", "9999-09-09T09:09:09Z"),
            "dns_token": u_saved.get("dns_token", ""),
            "bound_ip": u_saved.get("bound_ip", ""),
            "ip_locked": u_saved.get("ip_locked", False),
            "source_used": "NoDNS Mock (nội bộ)"
        }
    }

@app.post("/api/admin/check-user")
async def api_check_user(request: Request):
    body = await request.json()
    target = body.get("target", "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Vui lòng nhập username hoặc link!")

    resolved = resolve_locket_user(target)
    if not resolved or not resolved.get("uid"):
        raise HTTPException(status_code=400, detail=f"Không tìm thấy tài khoản Locket cho '{target}'")

    uid = resolved["uid"]
    username = resolved.get("username") or target
    avatar = resolved.get("avatar", "")
    rc = fetch_revenuecat_status(uid)

    return {
        "success": True,
        "user": {
            "username": username,
            "uid": uid,
            "avatar": avatar,
            "is_gold": rc.get("is_gold", False),
            "expires_date": rc.get("expires_date", "Unknown"),
            "alias_count": rc.get("alias_count", 0),
            "original_app_user_id": rc.get("original_app_user_id", "")
        }
    }

# API Quản lý Users NoDNS
@app.get("/api/admin/users")
async def api_get_users():
    expire_overdue_users()
    return load_users_db()

@app.post("/api/admin/users/reset-ip")
async def api_reset_user_ip(request: Request):
    body = await request.json()
    uid = (body.get("uid") or "").strip()
    new_ip = (body.get("bound_ip") or "").strip()
    if not uid:
        raise HTTPException(status_code=400, detail="Thiếu UID")
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.get("users", {})
        if uid not in users:
            raise HTTPException(status_code=404, detail="Không tìm thấy UID")
        users[uid]["bound_ip"] = new_ip
        users[uid]["ip_locked"] = False
        users[uid]["strict_ip_lock"] = False
        save_users_db(db)
    msg = f"Đã cập nhật IP ghi nhận: {new_ip}" if new_ip else "Đã xóa IP ghi nhận — tài khoản dùng tự do trên mọi mạng Wi-Fi / 4G!"
    return {"success": True, "message": msg, "bound_ip": new_ip}

def _sanitize_ascii_filename(name: str) -> str:
    import unicodedata
    s = str(name or "user").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r'[^a-zA-Z0-9_-]+', '_', s).strip('_')
    return s or "user"

def _build_user_mobileconfig_response(uid: str, u: dict) -> Response:
    import plistlib
    dns_token = u["dns_token"]
    server_ip = SERVER_DOMAIN_OR_IP if SERVER_DOMAIN_OR_IP not in ("localhost", "127.0.0.1") else get_local_ip()
    pkg_name = u.get("package_name") or "Locket Gold"
    u_name = u.get("name") or uid[:8]
    safe_name = _sanitize_ascii_filename(u_name)

    dns_settings = {
        "DNSProtocol": "HTTPS",
        "ServerURL": f"https://{server_ip}/dns-query/{dns_token}",
        "SupplementalMatchDomains": [
            "api.revenuecat.com",
            "revenuecat.com",
            "firebaseremoteconfig.googleapis.com",
            "firebaseremoteconfigrealtime.googleapis.com",
            "us-central1-locket-4252a.cloudfunctions.net",
            "firebaselogging.googleapis.com"
        ]
    }
    server_addrs = []
    try:
        ipaddress.ip_address(server_ip)
        server_addrs.append(server_ip)
    except ValueError:
        pass
    if DOH_TARGET_IPV6:
        try:
            ipaddress.ip_address(DOH_TARGET_IPV6)
            server_addrs.append(DOH_TARGET_IPV6)
        except ValueError:
            pass
    if server_addrs:
        dns_settings["ServerAddresses"] = server_addrs

    profile = {
        "PayloadDisplayName": f"Locket Gold - Tu Quang Nam Media ({u_name})",
        "PayloadDescription": f"Cấu hình DNS riêng cho {u_name} ({pkg_name}). Hỗ trợ chuyển mạng Wi-Fi / 4G liên tục.",
        "PayloadIdentifier": f"com.tuquangnam.locketgold.{dns_token}",
        "PayloadOrganization": "Locket Gold - Tu Quang Nam Media",
        "PayloadScope": "System",
        "PayloadType": "Configuration",
        "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"tmanh-{uid}-{dns_token}")).upper(),
        "PayloadVersion": 1,
        "PayloadRemovalDisallowed": False,
        "PayloadContent": [
            {
                "PayloadType": "com.apple.security.root",
                "PayloadIdentifier": "com.tuquangnam.ca",
                "PayloadUUID": "B2E8D93C-45AF-492B-A983-6D7E9F8A1B23",
                "PayloadVersion": 1,
                "PayloadDisplayName": "Locket Gold - Tu Quang Nam Media CA",
                "PayloadDescription": "Cài đặt chứng chỉ Root CA Locket Gold - Tu Quang Nam Media",
                "PayloadCertificateFileName": "LocketGoldTuQuangNamCA.cer",
                "PayloadContent": CA_DER_BYTES
            },
            {
                "PayloadType": "com.apple.dnsSettings.managed",
                "PayloadIdentifier": f"com.tuquangnam.dns.{dns_token}",
                "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"dns-{uid}-{dns_token}")).upper(),
                "PayloadVersion": 1,
                "PayloadDisplayName": f"Locket Gold - Tu Quang Nam Media ({u_name}) DNS",
                "PayloadDescription": f"Cấu hình DNS Over HTTPS riêng cho {u_name}",
                "ProhibitDisablement": False,
                "OnDemandRules": [
                    {"InterfaceTypeMatch": "Cellular", "Action": "Connect"},
                    {"InterfaceTypeMatch": "WiFi", "Action": "Connect"},
                    {"Action": "Connect"}
                ],
                "DNSSettings": dns_settings
            }
        ]
    }
    xml_bytes = plistlib.dumps(profile, fmt=plistlib.FMT_XML)
    return Response(
        content=xml_bytes,
        media_type="application/x-apple-aspen-config",
        headers={
            "Content-Disposition": f'attachment; filename="LocketGold_{safe_name}.mobileconfig"'
        }
    )

@app.get("/api/admin/users/mobileconfig")
async def api_admin_download_user_mobileconfig(uid: str, request: Request):
    """Chỉ Admin mới có quyền tải file cấu hình DNS riêng cho từng khách hàng (khóa theo IP máy)."""
    if not is_admin_authenticated(request):
        raise HTTPException(status_code=401, detail="Unauthorized")
    db = load_users_db()
    users = db.get("users", {})
    if uid not in users:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng")
    u = users[uid]
    if not u.get("dns_token"):
        u["dns_token"] = uuid.uuid4().hex[:16]
        save_users_db(db)
    return _build_user_mobileconfig_response(uid, u)

# =====================================================================
# TRANG KHÁCH HÀNG NHẬP LINK ACC LOCKET TẢI DNS RIÊNG (TỰ KHÓA IP)
# =====================================================================
@app.get("/tai-dns", response_class=HTMLResponse)
@app.get("/gold", response_class=HTMLResponse)
async def customer_dns_page():
    return """
    <!DOCTYPE html>
    <html lang="vi">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>Locket Gold - Tu Quang Nam Media | Tải Cấu Hình DNS</title>
      <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;600;700;800&display=swap" rel="stylesheet">
      <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
      <style>
        body { background: #06090e; color: #fff; font-family: 'Outfit', sans-serif; display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 100vh; padding: 20px; margin: 0; }
        .card { background: rgba(15, 23, 42, 0.88); border: 1px solid rgba(255, 215, 0, 0.3); border-radius: 24px; padding: 32px 24px; max-width: 460px; width: 100%; text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.5); box-sizing: border-box; }
        .gold-icon { width: 64px; height: 64px; background: linear-gradient(135deg, #ffe066 0%, #f59e0b 100%); border-radius: 20px; display: flex; align-items: center; justify-content: center; color: #000; font-size: 30px; margin: 0 auto 18px; }
        h1 { font-size: 23px; margin: 0 0 8px; background: linear-gradient(135deg, #ffe066 0%, #f59e0b 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
        p { font-size: 13.5px; color: #94a3b8; line-height: 1.5; margin: 0 0 20px; }
        input { width: 100%; padding: 14px 16px; border-radius: 14px; border: 1px solid rgba(255,255,255,0.15); background: rgba(0,0,0,0.4); color: #fff; font-size: 14.5px; font-family: inherit; box-sizing: border-box; margin-bottom: 14px; outline: none; }
        input:focus { border-color: #f59e0b; }
        .btn-install { width: 100%; display: flex; align-items: center; justify-content: center; gap: 10px; background: linear-gradient(135deg, #ffe066 0%, #f59e0b 100%); color: #000; font-weight: 700; padding: 15px 20px; border-radius: 14px; border: none; cursor: pointer; font-size: 15.5px; font-family: inherit; box-shadow: 0 0 20px rgba(245, 158, 11, 0.35); transition: transform 0.2s; }
        .btn-install:hover { transform: translateY(-2px); }
        .btn-install:disabled { opacity: 0.6; cursor: not-allowed; }
        .msg-box { margin-top: 14px; padding: 12px 14px; border-radius: 12px; font-size: 13px; display: none; text-align: left; }
        .msg-err { background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.4); color: #fca5a5; }
        .msg-ok { background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #6ee7b7; }
        .steps { text-align: left; background: rgba(0,0,0,0.3); padding: 16px; border-radius: 14px; margin-top: 20px; font-size: 12.5px; color: #cbd5e1; line-height: 1.6; }
        .steps li { margin-bottom: 6px; }
      </style>
    </head>
    <body>
      <div class="card">
        <div class="gold-icon"><i class="fa-solid fa-crown"></i></div>
        <h1>Locket Gold - Tu Quang Nam Media</h1>
        <p>Nhập link kết bạn Locket hoặc Username đã được Admin cấp quyền để tải cấu hình DNS riêng cho máy của bạn.</p>

        <form onsubmit="claimDns(event)">
          <input type="text" id="locket-target" placeholder="https://locket.cam/... hoặc @username" required>
          <button type="submit" class="btn-install" id="btn-claim">
            <i class="fa-brands fa-apple"></i>
            <span>Lên Gold & Tải Cấu Hình DNS</span>
          </button>
        </form>

        <div id="msg-box" class="msg-box"></div>

        <div class="steps">
          <b>📌 Hướng dẫn cài đặt trên iPhone (Safari):</b>
          <ol style="padding-left: 18px; margin: 8px 0 0;">
            <li>Nhập link acc Locket ở trên và bấm <b>Lên Gold & Tải Cấu Hình DNS</b>.</li>
            <li>Bấm <b>Cho phép</b> khi Safari hỏi tải về hồ sơ cấu hình.</li>
            <li>Vào <b>Cài đặt iPhone</b> &rarr; <b>Đã tải về hồ sơ</b> &rarr; Bấm <b>Cài đặt</b>.</li>
            <li>Vào <b>Cài đặt chung</b> &rarr; <b>Giới thiệu</b> &rarr; <b>Cài đặt tin cậy chứng nhận</b> &rarr; Gạt <b>BẬT</b> cho <b>Locket Gold - Tu Quang Nam Media CA</b>.</li>
            <li>Mở lại app Locket và tận hưởng Gold!</li>
          </ol>
        </div>
      </div>

      <script>
        async function claimDns(e) {
          e.preventDefault();
          const target = document.getElementById('locket-target').value.trim();
          const btn = document.getElementById('btn-claim');
          const box = document.getElementById('msg-box');
          if (!target) return;

          btn.disabled = true;
          btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra & tạo DNS...';
          box.style.display = 'none';

          try {
            const res = await fetch('/api/gold/claim-dns', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ target: target })
            });
            const data = await res.json();
            if (res.ok && data.success) {
              box.className = 'msg-box msg-ok';
              box.style.display = 'block';
              box.innerHTML = `✅ Đã xác thực <b>@${data.username}</b> (${data.package_name})!<br>Đang tải file <code>${data.filename}</code>...`;
              window.location.href = data.download_url;
            } else {
              box.className = 'msg-box msg-err';
              box.style.display = 'block';
              box.innerHTML = `❌ ${data.detail || data.message || 'Không thể tải DNS!'}`;
            }
          } catch (err) {
            box.className = 'msg-box msg-err';
            box.style.display = 'block';
            box.innerHTML = `❌ Lỗi kết nối: ${err.message}`;
          } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-brands fa-apple"></i> <span>Lên Gold & Tải Cấu Hình DNS</span>';
          }
        }
      </script>
    </body>
    </html>
    """

@app.post("/api/gold/claim-dns")
async def api_claim_customer_dns(request: Request):
    """Khách nhập link acc Locket -> kiểm tra đã được Admin duyệt chưa -> tự khóa IP máy -> trả link tải .mobileconfig theo tên acc."""
    body = await request.json()
    target = (body.get("target") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Vui lòng nhập link hoặc username Locket!")

    expire_overdue_users()
    db = load_users_db()
    users = db.get("users", {})

    resolved = resolve_locket_user(target)
    uid = resolved.get("uid") if resolved and resolved.get("uid") else None
    if not uid:
        clean_t = target.strip().lstrip("@").lower()
        if target in users:
            uid = target
        else:
            for k, val in users.items():
                if str(val.get("name", "")).strip().lstrip("@").lower() == clean_t:
                    uid = k
                    break
    if not uid:
        raise HTTPException(status_code=400, detail=f"Không tìm thấy tài khoản Locket '{target}'")

    client_ip = _get_client_ip(request)

    if uid not in users or users[uid].get("status") != "active":
        raise HTTPException(status_code=403, detail="Tài khoản chưa được Admin cấp quyền hoặc đã hết hạn!")

    u = users[uid]
    if u.get("strict_ip_lock", False) and client_ip:
        bound_ip = (u.get("bound_ip") or "").strip()
        if bound_ip and bound_ip != client_ip:
            raise HTTPException(status_code=403, detail="Tài khoản này đã khóa trên thiết bị/IP khác! Liên hệ Admin để đổi máy.")

    if not u.get("dns_token"):
        u["dns_token"] = uuid.uuid4().hex[:16]
    if client_ip:
        u["last_ip"] = client_ip
        CLIENT_IP_TO_UID[client_ip] = uid
    if resolved and resolved.get("username") and (not u.get("name") or u.get("name", "").startswith(("User ", "Người dùng "))):
        u["name"] = resolved["username"]
    save_users_db(db)

    u_name = u.get("name") or (resolved.get("username") if resolved else None) or uid[:8]
    safe_name = _sanitize_ascii_filename(u_name)
    return {
        "success": True,
        "uid": uid,
        "username": u_name,
        "package_name": u.get("package_name") or "Locket Gold",
        "filename": f"LocketGold_{safe_name}.mobileconfig",
        "download_url": f"/api/gold/download-dns?uid={urllib.parse.quote(uid)}&token={urllib.parse.quote(u['dns_token'])}"
    }

@app.get("/api/gold/download-dns")
async def api_download_customer_dns(uid: str, token: str, request: Request):
    """Tải file .mobileconfig riêng của khách."""
    client_ip = _get_client_ip(request)
    expire_overdue_users()
    with _USERS_DB_LOCK:
        db = load_users_db()
        u = db.get("users", {}).get(uid)
        if not u or u.get("status") != "active" or u.get("dns_token") != token:
            raise HTTPException(status_code=403, detail="Liên kết tải DNS không hợp lệ hoặc đã hết hạn!")

        if u.get("strict_ip_lock", False) and client_ip:
            bound_ip = (u.get("bound_ip") or "").strip()
            if bound_ip and bound_ip != client_ip:
                raise HTTPException(status_code=403, detail="IP máy không khớp với thiết bị đã kích hoạt!")

        if client_ip:
            u["last_ip"] = client_ip
            if not u.get("bound_ip"):
                u["bound_ip"] = client_ip
            CLIENT_IP_TO_UID[client_ip] = uid
            save_users_db(db)

    return _build_user_mobileconfig_response(uid, u)

# =====================================================================
# KHUNG VIỀN RIÊNG TƯ THEO TỪNG NGƯỜI DÙNG
# =====================================================================
USER_FRAME_SESSIONS = {}
USER_CAPTION_SESSIONS = {}

def _find_uid_by_ip(client_ip: str) -> str:
    if not client_ip:
        return ""
    mapped = CLIENT_IP_TO_UID.get(client_ip)
    if mapped and _is_real_locket_uid(mapped):
        return mapped
    db = load_users_db()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    for uid, u in db.get("users", {}).items():
        if u.get("status") == "active":
            exp_dt = parse_datetime_safe(u.get("expires_at", ""))
            if exp_dt and now_utc > exp_dt:
                continue
            b_ip = (u.get("bound_ip") or "").strip()
            if u.get("last_ip") == client_ip or (b_ip and b_ip == client_ip):
                return uid
    return ""

def _resolve_uid_from_target_or_db(target: str, users: dict) -> tuple[str | None, dict | None]:
    resolved = resolve_locket_user(target)
    uid = resolved.get("uid") if resolved and resolved.get("uid") else None
    if not uid:
        clean_t = target.strip().lstrip("@").lower()
        if target in users:
            uid = target
        else:
            for k, val in users.items():
                if str(val.get("name", "")).strip().lstrip("@").lower() == clean_t:
                    uid = k
                    break
    return uid, resolved

def _validate_transparent_frame(img_bytes: bytes) -> tuple[bool, str, bytes | None, int]:
    """Kiểm tra chặt chẽ ảnh tải lên có phải khung trong suốt sử dụng được hay không."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(img_bytes))
        im.load()
    except Exception:
        return False, "Tệp không phải ảnh hợp lệ. Vui lòng chọn file ảnh PNG!", None, 0

    has_alpha = ("A" in im.getbands()) or ("transparency" in im.info)
    if not has_alpha:
        return False, "Ảnh này không có nền trong suốt! Vui lòng dùng ảnh PNG đã tách nền (trong suốt phần giữa).", None, 0

    rgba = im.convert("RGBA")
    small = rgba.resize((120, 120), Image.Resampling.NEAREST)
    alpha_data = list(small.getchannel("A").getdata())
    total_px = len(alpha_data)
    trans_px = sum(1 for a in alpha_data if a < 128)
    opaque_px = total_px - trans_px
    trans_ratio = trans_px / total_px
    opaque_ratio = opaque_px / total_px

    if trans_ratio < 0.10:
        return False, "Ảnh không có vùng trong suốt đủ lớn (dưới 10%) để hiển thị ảnh chụp!", None, 0
    if opaque_ratio < 0.02:
        return False, "Ảnh bị trống hoàn toàn (không có phần viền khung), không thể sử dụng!", None, 0

    out_buf = io.BytesIO()
    rgba.save(out_buf, format="PNG")
    png_bytes = out_buf.getvalue()

    # Đếm số ô trong suốt (để hỗ trợ khung 1 ô hoặc photobooth nhiều ô)
    tmp_path = os.path.join(USER_FRAMES_DIR, f"_tmp_check_{uuid.uuid4().hex[:8]}.png")
    slots_cnt = 0
    try:
        with open(tmp_path, "wb") as tf:
            tf.write(png_bytes)
        slots_cnt = len(detect_photobooth_slots(tmp_path))
        PHOTOBOOTH_SLOT_CACHE.pop(tmp_path, None)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    return True, "", png_bytes, slots_cnt

def _build_private_filter_meta(uid: str, fid: str, name: str, slots_cnt: int = 1) -> dict:
    url = f"https://us-central1-locket-4252a.cloudfunctions.net/user-frames/{uid}/{fid}.png"
    return {
        "uid": fid,
        "id": fid,
        "name": name,
        "category": "Khung Riêng Của Bạn ✨",
        "prompt": fid,
        "style": "cutout",
        "type": "normal",
        "filterType": "normal",
        "overlay": True,
        "imageUrl": url,
        "iconUrl": url,
        "overlayImageUrl": url,
        "overlayImageURL": url,
        "tintColor": "#F59E0B",
        "colors": ["#F59E0B", "#FDE68A"],
        "captureButtonColors": ["#F59E0B", "#FDE68A"],
        "icon": {
            "url": url,
            "iconUrl": url,
            "remoteImage": url,
            "sfSymbol": "square.grid.2x2" if slots_cnt >= 2 else "rectangle",
            "symbol": "square.grid.2x2" if slots_cnt >= 2 else "rectangle",
            "emoji": "✨"
        },
        "outputUrl": None,
        "productUrl": None,
        "textColor": "#FFFFFF",
        "referenceImages": [],
        "requires_gold": False,
        "requiresGold": False,
        "is_gold": False,
        "isGold": False,
        "unlocked": True,
        "is_unlocked": True,
        "isUnlocked": True,
        "free": True,
        "allowsTryFilter": True,
        "allows_try_filter": True,
        "tryButtonEnabled": True,
        "try_button_enabled": True
    }

def _inject_user_custom_frames_into_cfc(uid: str, cfc: dict):
    if not uid:
        return
    db = load_users_db()
    u = db.get("users", {}).get(uid)
    if not u or u.get("status") != "active":
        return
    cframes = u.get("custom_frames") or []
    if not cframes:
        return

    cat_name = "Khung Riêng Của Bạn ✨"
    fids = [cf["id"] for cf in cframes]
    metas = [_build_private_filter_meta(uid, cf["id"], cf.get("name") or cf["id"], cf.get("slots", 1)) for cf in cframes]

    for sheet_key in ("sheet_filters", "sheetFilters"):
        sheet = cfc.setdefault(sheet_key, [])
        sheet = [c for c in sheet if (c.get("title", {}).get("vi") != cat_name and c.get("title", {}).get("en") != cat_name)]
        sheet.insert(0, {"title": {"en": cat_name, "vi": cat_name}, "filter_ids": list(fids)})
        cfc[sheet_key] = sheet

    for picker_key in ("picker_filters", "pickerFilters"):
        picker = cfc.setdefault(picker_key, [])
        for fid in reversed(fids):
            if fid in picker:
                picker.remove(fid)
            picker.insert(0, fid)

    for flist_key in ("remote_filters", "remoteFilters", "filters"):
        flist = cfc.setdefault(flist_key, [])
        flist = [f for f in flist if (f.get("id") if isinstance(f, dict) else f) not in fids]
        cfc[flist_key] = list(metas) + flist

def _require_user_frame_session(request: Request) -> tuple[str, dict, dict]:
    token = request.headers.get("x-user-token") or request.cookies.get("user_frame_session") or ""
    sess = USER_FRAME_SESSIONS.get(token)
    if not sess:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập lại bằng link acc Locket!")
    uid = sess["uid"]
    client_ip = _get_client_ip(request)
    expire_overdue_users()
    db = load_users_db()
    u = db.get("users", {}).get(uid)
    if not u or u.get("status") != "active":
        raise HTTPException(status_code=403, detail="Tài khoản chưa được Admin cấp quyền hoặc đã hết hạn!")
    if u.get("strict_ip_lock", False):
        bound_ip = (u.get("bound_ip") or "").strip()
        if bound_ip and client_ip and bound_ip != client_ip:
            raise HTTPException(status_code=403, detail="Sai IP máy! Bạn chỉ được phép thao tác trên đúng thiết bị đã khóa IP.")
    return uid, u, db

@app.get("/khung-rieng", response_class=HTMLResponse)
@app.get("/my-frame", response_class=HTMLResponse)
@app.get("/user-frames", response_class=HTMLResponse)
async def user_frames_portal_page():
    html_path = os.path.join(BASE_DIR, "templates", "user_frames.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    return HTMLResponse("<h1>Templates/user_frames.html not found</h1>")

@app.post("/api/user-frames/login")
async def api_user_frames_login(request: Request, response: Response):
    body = await request.json()
    target = (body.get("target") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Vui lòng nhập link acc Locket hoặc username!")

    expire_overdue_users()
    db = load_users_db()
    users = db.get("users", {})
    uid, resolved = _resolve_uid_from_target_or_db(target, users)
    if not uid or uid not in users or users[uid].get("status") != "active":
        raise HTTPException(status_code=403, detail="Tài khoản chưa được Admin cấp quyền hoặc đã hết hạn!")

    u = users[uid]
    client_ip = _get_client_ip(request)
    bound_ip = (u.get("bound_ip") or "").strip()
    if u.get("strict_ip_lock", False) and bound_ip and client_ip and bound_ip != client_ip:
        raise HTTPException(status_code=403, detail=f"Sai IP máy! Tài khoản này chỉ cho phép đăng nhập từ IP đã cài DNS ({bound_ip}).")

    sess_token = uuid.uuid4().hex
    USER_FRAME_SESSIONS[sess_token] = {"uid": uid, "bound_ip": bound_ip or client_ip, "created_at": time.time()}
    response.set_cookie(key="user_frame_session", value=sess_token, max_age=7 * 86400, httponly=False, samesite="lax", path="/")
    return {
        "success": True,
        "token": sess_token,
        "uid": uid,
        "username": u.get("name") or (resolved.get("username") if resolved else uid[:8]),
        "bound_ip": bound_ip or client_ip
    }

@app.post("/api/user-frames/logout")
async def api_user_frames_logout(request: Request, response: Response):
    token = request.headers.get("x-user-token") or request.cookies.get("user_frame_session") or ""
    USER_FRAME_SESSIONS.pop(token, None)
    response.delete_cookie("user_frame_session", path="/")
    return {"success": True}

@app.get("/api/user-frames/list")
async def api_user_frames_list(request: Request):
    uid, u, _ = _require_user_frame_session(request)
    return {"success": True, "uid": uid, "username": u.get("name", uid), "bound_ip": u.get("bound_ip", ""), "frames": u.get("custom_frames", [])}

@app.post("/api/user-frames/upload")
async def api_user_frames_upload(request: Request):
    uid, u, db = _require_user_frame_session(request)
    form = await request.form()
    file = form.get("file")
    name = (form.get("name") or "").strip()
    if not file:
        raise HTTPException(status_code=400, detail="Vui lòng chọn file ảnh khung từ máy!")
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File ảnh rỗng!")

    ok, err_msg, png_bytes, slots_cnt = _validate_transparent_frame(raw_bytes)
    if not ok:
        raise HTTPException(status_code=400, detail=err_msg)

    fid = f"uframe_{uid[:6].lower()}_{uuid.uuid4().hex[:8]}"
    user_dir = os.path.join(USER_FRAMES_DIR, uid)
    os.makedirs(user_dir, exist_ok=True)
    save_path = os.path.join(user_dir, f"{fid}.png")
    with open(save_path, "wb") as f:
        f.write(png_bytes)

    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    frame_entry = {
        "id": fid,
        "name": name or f"Khung Riêng {len(u.get('custom_frames', [])) + 1}",
        "filename": f"{fid}.png",
        "slots": slots_cnt,
        "created_at": now_str
    }
    u.setdefault("custom_frames", []).insert(0, frame_entry)
    save_users_db(db)
    return {"success": True, "frame": frame_entry, "message": "Đã thêm khung riêng thành công!"}

@app.post("/api/user-frames/delete")
async def api_user_frames_delete(request: Request):
    uid, u, db = _require_user_frame_session(request)
    body = await request.json()
    fid = (body.get("frame_id") or "").strip()
    if not fid:
        raise HTTPException(status_code=400, detail="Thiếu frame_id")
    cframes = u.get("custom_frames", [])
    u["custom_frames"] = [cf for cf in cframes if cf.get("id") != fid]
    save_users_db(db)
    p = os.path.join(USER_FRAMES_DIR, uid, f"{fid}.png")
    if os.path.exists(p):
        try:
            os.remove(p)
        except Exception:
            pass
    return {"success": True}

@app.get("/user-frames/{uid}/{filename:path}")
async def serve_private_user_frame(uid: str, filename: str, request: Request):
    """Phục vụ file khung riêng cho tài khoản đang hoạt động."""
    client_ip = _get_client_ip(request)
    db = load_users_db()
    u = db.get("users", {}).get(uid)
    if not u:
        raise HTTPException(status_code=404, detail="Frame not found")
    if u.get("status") != "active" and not is_admin_authenticated(request):
        raise HTTPException(status_code=403, detail="Không có quyền truy cập khung riêng này!")
    if u.get("strict_ip_lock", False):
        bound_ip = (u.get("bound_ip") or "").strip()
        if bound_ip and client_ip and bound_ip != client_ip and not is_admin_authenticated(request):
            raise HTTPException(status_code=403, detail="Không có quyền truy cập khung riêng này!")
    safe_fn = os.path.basename(filename)
    p = os.path.join(USER_FRAMES_DIR, uid, safe_fn)
    if not os.path.exists(p) or not os.path.isfile(p):
        raise HTTPException(status_code=404, detail="Frame not found")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?$")
_CUSTOM_CAPTION_SECTION = "Cap Riêng Của Bạn 🎨"


def _normalize_hex_color(val: str, default: str = "#FFFFFF") -> str:
    s = str(val or "").strip()
    if s and not s.startswith("#"):
        s = "#" + s
    return s.upper() if _HEX_COLOR_RE.match(s) else default


def _build_private_caption_overlay_item(cc: dict, sort_order: int = 0) -> dict:
    cid = str(cc.get("id") or "").strip()
    colors = [
        _normalize_hex_color(c, "#FF5F6D")
        for c in (cc.get("bg_colors") or [])
        if str(c or "").strip()
    ]
    if not colors:
        colors = ["#FF5F6D", "#FFC371"]
    cap_body = {
        "type": "static_content",
        "text": str(cc.get("text") or "").strip(),
        "max_lines": 2 if int(cc.get("max_lines", 1) or 1) >= 2 else 1,
        "text_color": _normalize_hex_color(cc.get("text_color"), "#FFFFFF"),
        "background": {"colors": colors[:3]},
    }
    emoji = str(cc.get("emoji") or "").strip()
    if emoji:
        cap_obj = {"type": "emoji", "data": emoji[:12]}
        cap_body["icon"] = cap_obj
    return {
        "overlay_id": f"caption:{cid}",
        "source": "remote",
        "caption": cap_body,
        "sort_order": sort_order,
    }


def _inject_user_custom_captions_into_entries(uid: str, u_entries: dict):
    """Inject private color captions belonging solely to uid into a deep-copied entries dict."""
    if not uid:
        return
    db = load_users_db()
    u = db.get("users", {}).get(uid)
    if not u or u.get("status") != "active":
        return
    ccaps = u.get("custom_captions") or []
    if not ccaps:
        return

    custom_items = []
    custom_short_ids = []
    for idx, cc in enumerate(ccaps):
        cid = str(cc.get("id") or "").strip()
        text = str(cc.get("text") or "").strip()
        if not cid or not text:
            continue
        custom_items.append(_build_private_caption_overlay_item(cc, sort_order=idx))
        custom_short_ids.append(cid)
    if not custom_items:
        return

    try:
        overlay_items = json.loads(u_entries.get("overlay_items", "[]"))
        if not isinstance(overlay_items, list):
            overlay_items = []
    except Exception:
        overlay_items = []

    overlay_items = [s for s in overlay_items if isinstance(s, dict) and s.get("section") != _CUSTOM_CAPTION_SECTION]
    overlay_items.insert(0, {"section": _CUSTOM_CAPTION_SECTION, "items": custom_items})
    u_entries["overlay_items"] = json.dumps(overlay_items, ensure_ascii=False)

    for cap_key in (
        "overlay_items_enabled",
        "ios_overlay_items_enabled",
        "android_overlay_items_enabled",
        "overlay_dynamic_captions",
        "android_overlay_dynamic_captions",
    ):
        try:
            cur_list = json.loads(u_entries.get(cap_key, "[]"))
            if not isinstance(cur_list, list):
                cur_list = []
        except Exception:
            cur_list = []
        merged = []
        seen = set()
        for cid in custom_short_ids + [str(x) for x in cur_list]:
            if cid and cid not in seen:
                seen.add(cid)
                merged.append(cid)
        u_entries[cap_key] = json.dumps(merged, ensure_ascii=False)

    u_entries["overlay_navigator_enabled"] = "true"
    u_entries["captions_enabled"] = "true"
    u_entries["legacy_captions_enabled"] = "true"


def _get_user_caption_expected_ip(u: dict) -> str:
    return (u.get("bound_ip") or u.get("last_ip") or "").strip()


def _require_user_caption_session(request: Request) -> tuple[str, dict, dict]:
    token = request.headers.get("x-user-token") or request.cookies.get("user_caption_session") or ""
    sess = USER_CAPTION_SESSIONS.get(token)
    if not sess:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập lại bằng link acc Locket từ đúng thiết bị/IP!")
    uid = sess["uid"]
    client_ip = _get_client_ip(request)
    expire_overdue_users()
    db = load_users_db()
    u = db.get("users", {}).get(uid)
    if not u or u.get("status") != "active":
        USER_CAPTION_SESSIONS.pop(token, None)
        raise HTTPException(status_code=403, detail="Tài khoản chưa được kích hoạt Gold hoặc đã hết hạn!")
    expected_ip = _get_user_caption_expected_ip(u)
    if not expected_ip or not client_ip or expected_ip != client_ip:
        raise HTTPException(
            status_code=403,
            detail=f"Sai địa chỉ IP! Trang cap màu riêng chỉ mở cho đúng IP tài khoản ({expected_ip or 'chưa gắn IP'})."
        )
    return uid, u, db


def _parse_caption_payload(body: dict) -> dict:
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Vui lòng nhập nội dung cap!")
    if len(text) > 80:
        raise HTTPException(status_code=400, detail="Nội dung cap tối đa 80 ký tự!")

    emoji = str(body.get("emoji") or "").strip()[:12]
    raw_colors = body.get("bg_colors")
    if isinstance(raw_colors, str):
        raw_colors = [c.strip() for c in raw_colors.split(",") if c.strip()]
    if not isinstance(raw_colors, list) or not raw_colors:
        c1 = body.get("color1") or "#FF5F6D"
        c2 = body.get("color2") or ""
        c3 = body.get("color3") or ""
        raw_colors = [c for c in (c1, c2, c3) if str(c).strip()]

    bg_colors = []
    for c in raw_colors[:3]:
        norm = _normalize_hex_color(c, "")
        if not norm:
            raise HTTPException(status_code=400, detail=f"Mã màu nền không hợp lệ: '{c}'")
        bg_colors.append(norm)
    if not bg_colors:
        raise HTTPException(status_code=400, detail="Vui lòng chọn ít nhất 1 mã màu nền hợp lệ!")

    raw_tc = str(body.get("text_color") or "#FFFFFF").strip()
    text_color = _normalize_hex_color(raw_tc, "")
    if not text_color:
        raise HTTPException(status_code=400, detail=f"Mã màu chữ không hợp lệ: '{raw_tc}'")

    raw_ml = body.get("max_lines", 1)
    try:
        max_lines = 2 if int(raw_ml or 1) >= 2 else 1
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Số dòng tối đa không hợp lệ!")
    return {
        "text": text,
        "emoji": emoji,
        "bg_colors": bg_colors,
        "text_color": text_color,
        "max_lines": max_lines,
    }


@app.get("/cap-mau", response_class=HTMLResponse)
@app.get("/cap-rieng", response_class=HTMLResponse)
@app.get("/user-captions", response_class=HTMLResponse)
@app.get("/my-caption", response_class=HTMLResponse)
async def user_captions_portal_page():
    html_path = os.path.join(BASE_DIR, "templates", "user_captions.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    return HTMLResponse("<h1>Templates/user_captions.html not found</h1>")


@app.get("/api/user-captions/my-ip")
async def api_user_captions_my_ip(request: Request):
    return {"ip": _get_client_ip(request)}


@app.post("/api/user-captions/login")
async def api_user_captions_login(request: Request, response: Response):
    body = await request.json()
    target = (body.get("target") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Vui lòng nhập link acc Locket hoặc username!")

    client_ip = _get_client_ip(request)
    if not client_ip:
        raise HTTPException(status_code=403, detail="Không xác định được địa chỉ IP của bạn!")

    expire_overdue_users()
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.get("users", {})
        uid, resolved = _resolve_uid_from_target_or_db(target, users)
        if not uid or uid not in users or users[uid].get("status") != "active":
            raise HTTPException(status_code=403, detail="Tài khoản chưa kích hoạt Gold hoặc chưa kết nối Locket trên hệ thống!")

        u = users[uid]
        expected_ip = _get_user_caption_expected_ip(u)
        if expected_ip:
            if expected_ip != client_ip:
                raise HTTPException(
                    status_code=403,
                    detail=f"Sai địa chỉ IP! IP hiện tại ({client_ip}) không khớp với IP tài khoản ({expected_ip})."
                )
        else:
            u["last_ip"] = client_ip
            save_users_db(db)
            expected_ip = client_ip

    sess_token = uuid.uuid4().hex
    USER_CAPTION_SESSIONS[sess_token] = {"uid": uid, "ip": expected_ip, "created_at": time.time()}
    response.set_cookie(key="user_caption_session", value=sess_token, max_age=7 * 86400, httponly=False, samesite="lax", path="/")
    return {
        "success": True,
        "token": sess_token,
        "uid": uid,
        "username": u.get("name") or (resolved.get("username") if resolved else uid[:8]),
        "bound_ip": expected_ip,
    }


@app.post("/api/user-captions/logout")
async def api_user_captions_logout(request: Request, response: Response):
    token = request.headers.get("x-user-token") or request.cookies.get("user_caption_session") or ""
    USER_CAPTION_SESSIONS.pop(token, None)
    response.delete_cookie("user_caption_session", path="/")
    return {"success": True}


@app.get("/api/user-captions/list")
async def api_user_captions_list(request: Request):
    uid, u, _ = _require_user_caption_session(request)
    return {
        "success": True,
        "uid": uid,
        "username": u.get("name", uid),
        "bound_ip": _get_user_caption_expected_ip(u),
        "captions": u.get("custom_captions", []),
    }


@app.post("/api/user-captions/create")
async def api_user_captions_create(request: Request):
    uid, _, _ = _require_user_caption_session(request)
    body = await request.json()
    parsed = _parse_caption_payload(body)

    with _USERS_DB_LOCK:
        db = load_users_db()
        u = db.get("users", {}).get(uid)
        if not u or u.get("status") != "active":
            raise HTTPException(status_code=403, detail="Tài khoản không còn quyền hoạt động!")
        ccaps = u.setdefault("custom_captions", [])
        if len(ccaps) >= 100:
            raise HTTPException(status_code=400, detail="Mỗi tài khoản tối đa 100 cap màu riêng!")

        cid = f"ucap_{uid[:6].lower()}_{uuid.uuid4().hex[:8]}"
        now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        cap_entry = {
            "id": cid,
            **parsed,
            "created_at": now_str,
            "updated_at": now_str,
        }
        ccaps.insert(0, cap_entry)
        save_users_db(db)

    return {"success": True, "caption": cap_entry, "message": "Đã tạo cap màu riêng cho tài khoản của bạn!"}


@app.post("/api/user-captions/update")
async def api_user_captions_update(request: Request):
    uid, _, _ = _require_user_caption_session(request)
    body = await request.json()
    cid = str(body.get("caption_id") or body.get("id") or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Thiếu caption_id!")
    parsed = _parse_caption_payload(body)

    with _USERS_DB_LOCK:
        db = load_users_db()
        u = db.get("users", {}).get(uid)
        if not u or u.get("status") != "active":
            raise HTTPException(status_code=403, detail="Tài khoản không còn quyền hoạt động!")
        ccaps = u.get("custom_captions", [])
        target_cap = next((c for c in ccaps if c.get("id") == cid), None)
        if not target_cap:
            raise HTTPException(status_code=404, detail="Không tìm thấy cap màu trong tài khoản của bạn!")
        target_cap.update(parsed)
        target_cap["updated_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        save_users_db(db)

    return {"success": True, "caption": target_cap, "message": "Đã cập nhật cap màu riêng!"}


@app.post("/api/user-captions/delete")
async def api_user_captions_delete(request: Request):
    uid, _, _ = _require_user_caption_session(request)
    body = await request.json()
    cid = str(body.get("caption_id") or body.get("id") or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Thiếu caption_id!")

    with _USERS_DB_LOCK:
        db = load_users_db()
        u = db.get("users", {}).get(uid)
        if not u:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng!")
        before = len(u.get("custom_captions", []))
        u["custom_captions"] = [c for c in u.get("custom_captions", []) if c.get("id") != cid]
        if len(u["custom_captions"]) == before:
            raise HTTPException(status_code=404, detail="Không tìm thấy cap màu trong tài khoản của bạn!")
        save_users_db(db)

    return {"success": True}

@app.post("/api/admin/users/toggle")
async def api_toggle_user(request: Request):
    body = await request.json()
    uid = body.get("uid")
    status = body.get("status")
    if not uid:
        raise HTTPException(status_code=400, detail="Thiếu UID")
    with _USERS_DB_LOCK:
        db = load_users_db()
        if uid in db.get("users", {}):
            db["users"][uid]["status"] = status
            if status == "active":
                db["users"][uid].pop("cancelled_at", None)
            save_users_db(db)
            return {"success": True, "message": f"Đã chuyển '{uid}' sang trạng thái {status}"}
    raise HTTPException(status_code=404, detail="Không tìm thấy UID")

@app.post("/api/admin/users/delete")
async def api_delete_user(request: Request):
    body = await request.json()
    uid = body.get("uid")
    with _USERS_DB_LOCK:
        db = load_users_db()
        if uid in db.get("users", {}):
            del db["users"][uid]
            save_users_db(db)
            return {"success": True}
    raise HTTPException(status_code=404, detail="Không tìm thấy UID")

@app.post("/api/admin/users/add")
async def api_add_user(request: Request):
    body = await request.json()
    uid = body.get("uid", "").strip()
    if not uid:
        raise HTTPException(status_code=400, detail="Thiếu UID")
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.setdefault("users", {})
        existing = users.get(uid, {})
        now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        merged = dict(existing)
        merged.setdefault("dns_token", uuid.uuid4().hex[:16])
        merged.setdefault("created_at", now_str)
        merged.setdefault("ip_locked", False)
        merged["last_seen"] = now_str
        for field in ("name", "status", "package_id", "package_name", "expires_at", "note", "created_by", "created_by_name", "bound_ip", "ip_locked"):
            if field in body and body[field] is not None:
                merged[field] = body[field]
        if not merged.get("name"):
            merged["name"] = f"Người dùng {uid[:6]}"
        if not merged.get("status"):
            merged["status"] = "active"
        if not merged.get("package_id"):
            merged["package_id"] = "lifetime"
        if not merged.get("package_name"):
            merged["package_name"] = "Gói Vĩnh Viễn"
        if not merged.get("expires_at"):
            merged["expires_at"] = "9999-09-09T09:09:09Z"
        if merged.get("status") == "active":
            merged.pop("cancelled_at", None)
        users[uid] = merged
        save_users_db(db)
    return {"success": True}

@app.post("/api/admin/users/set-frame")
async def api_set_user_frame(request: Request):
    body = await request.json()
    uid = body.get("uid", "").strip()
    frame = body.get("frame", "").strip()
    frame_updated_at = body.get("frame_updated_at", int(time.time()))
    if not uid:
        raise HTTPException(status_code=400, detail="Thiếu UID")
    with _USERS_DB_LOCK:
        db = load_users_db()
        if uid in db.get("users", {}):
            db["users"][uid]["frame"] = frame
            db["users"][uid]["frame_updated_at"] = frame_updated_at
            save_users_db(db)
            return {"success": True, "message": f"Đã cập nhật khung viền cho '{uid}'"}
    raise HTTPException(status_code=404, detail="Không tìm thấy UID")

@app.post("/api/admin/config")
async def api_update_config(request: Request):
    body = await request.json()
    mode = body.get("mode")
    if mode in ("all_active", "whitelist_only"):
        with _USERS_DB_LOCK:
            db = load_users_db()
            db.setdefault("config", {})["mode"] = mode
            save_users_db(db)
        return {"success": True, "mode": mode}
    raise HTTPException(status_code=400, detail="Chế độ không hợp lệ")

@app.post("/api/admin/sync-db")
async def api_sync_db(request: Request):
    body = await request.json()
    if isinstance(body, dict) and "users" in body:
        save_users_db(body)
        print(f"🔄 [SYNC DB] Đã đồng bộ {len(body.get('users', {}))} users từ Web Admin!")
        return {"success": True, "count": len(body.get("users", {}))}
    raise HTTPException(status_code=400, detail="Dữ liệu không hợp lệ")

@app.get("/api/admin/config/welcome")
async def api_get_welcome_config(request: Request):
    if not is_admin_authenticated(request):
        raise HTTPException(status_code=401, detail="Unauthorized")
    cfg = {}
    if os.path.exists(REMOTE_CONFIG_FILE):
        try:
            with open(REMOTE_CONFIG_FILE, "r", encoding="utf-8") as f:
                rc = json.load(f)
            raw = rc.get("entries", {}).get("feature_discovery_popup_config", "{}")
            cfg = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except Exception:
            pass
    fset = (cfg.get("feature_set") or [{}])[0]
    return {
        "success": True,
        "tag": cfg.get("tag", "LOCKET GOLD"),
        "title": cfg.get("title", "Welcome to Locket Gold!"),
        "body": fset.get("body", ""),
        "imageURL": fset.get("imageURL", ""),
        "button_title": cfg.get("primary_button_title", "Xong"),
        "campaign": cfg.get("campaign", "")
    }

@app.post("/api/admin/config/welcome")
async def api_set_welcome_config(request: Request):
    if not is_admin_authenticated(request):
        raise HTTPException(status_code=401, detail="Unauthorized")
    form = await request.form()
    file = form.get("file")
    tag = (form.get("tag") or "LOCKET GOLD").strip()
    title = (form.get("title") or "Welcome to Locket Gold!").strip()
    body_text = (form.get("body") or "Chúc bạn có trải nghiệm vui vẻ 💕").strip()
    btn_title = (form.get("button_title") or "Xong").strip()
    image_url = (form.get("image_url") or "").strip()

    if file and hasattr(file, "read"):
        img_bytes = await file.read()
        if img_bytes:
            static_dir = os.path.join(BASE_DIR, "static")
            os.makedirs(static_dir, exist_ok=True)
            ext = ".png" if img_bytes[:4] == b"\x89PNG" else ".jpg"
            fn = f"welcome_{int(time.time())}{ext}"
            with open(os.path.join(static_dir, fn), "wb") as wf:
                wf.write(img_bytes)
            image_url = f"https://us-central1-locket-4252a.cloudfunctions.net/static/{fn}"

    with open(REMOTE_CONFIG_FILE, "r", encoding="utf-8") as f:
        rc = json.load(f)
    entries = rc.setdefault("entries", {})
    raw = entries.get("feature_discovery_popup_config", "{}")
    cfg = json.loads(raw) if isinstance(raw, str) else (raw or {})
    cfg["tag"] = tag
    cfg["title"] = title
    cfg["primary_button_title"] = btn_title
    cfg["campaign"] = f"locket_gold_welcome_{int(time.time())}"
    if not image_url:
        image_url = ((cfg.get("feature_set") or [{}])[0]).get("imageURL", "")
    cfg["feature_set"] = [{"title": "", "body": body_text, "imageURL": image_url}]
    entries["feature_discovery_popup_config"] = json.dumps(cfg, ensure_ascii=False)
    rc["templateVersion"] = str(int(time.time() * 1000))
    with open(REMOTE_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(rc, f, ensure_ascii=False, indent=2)
    return {"success": True, "imageURL": image_url, "campaign": cfg["campaign"], "message": "Đã cập nhật ảnh chào mừng Locket!"}

# ==============================================================================
# QUẢN LÝ LƯỢT FILTER AI & TOKEN KIRA CHO SERVER
# ==============================================================================
OUT_OF_AI_CREDITS_FILENAME = "out_of_ai_credits.jpg"
OUT_OF_AI_CREDITS_URL = f"https://firebaseremoteconfig.googleapis.com/assets/frames/{OUT_OF_AI_CREDITS_FILENAME}"

def get_out_of_ai_credits_url(request: Request = None) -> str:
    req_host = ""
    if request:
        req_host = request.headers.get("host") or ""
    if req_host and any(req_host.startswith(p) for p in ("192.168.", "10.", "172.", "127.", "localhost")):
        return f"http://{req_host}/ai-filters/{OUT_OF_AI_CREDITS_FILENAME}"
    if SERVER_DOMAIN_OR_IP and any(SERVER_DOMAIN_OR_IP.startswith(p) for p in ("192.168.", "10.", "172.")):
        port = int(os.environ.get("PORT", 8080))
        return f"http://{SERVER_DOMAIN_OR_IP}:{port}/ai-filters/{OUT_OF_AI_CREDITS_FILENAME}"
    return f"https://us-central1-locket-4252a.cloudfunctions.net/ai-filters/{OUT_OF_AI_CREDITS_FILENAME}"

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
        print(f"Lỗi lấy lượt AI: {e}")
    return 0

def add_ai_credits(uid: str, delta: int, name: str = "", note: str = "") -> tuple[int, dict]:
    """Cộng hoặc trừ lượt AI cho user."""
    try:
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
                "ai_credits": max(0, delta),
                "ai_credits_used": 0,
                "ai_credits_purchased": max(0, delta),
                "note": note
            }
            save_users_db(db)
            return users[uid]["ai_credits"], users[uid]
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
            return new_credits, u
    except Exception as e:
        print(f"Lỗi cộng lượt AI: {e}")
        return 0, {}

def consume_ai_credit(uid: str, amount: int = 1) -> tuple[bool, int]:
    """Trừ 1 lượt AI khi người dùng chụp ảnh/dùng filter AI thành công."""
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
        print(f"Lỗi trừ lượt AI: {e}")
        return False, 0

@app.get("/api/ai-credits")
async def api_get_ai_credits(request: Request, uid: str = ""):
    client_ip = request.client.host if request.client else ""
    target_uid = uid or CLIENT_IP_TO_UID.get(client_ip) or ""
    credits = get_ai_credits(target_uid) if target_uid else 0
    return {"success": True, "uid": target_uid, "credits": credits}

@app.post("/api/admin/users/ai-credits")
async def api_admin_ai_credits(request: Request):
    body = await request.json()
    uid = body.get("uid")
    delta = int(body.get("delta", 0))
    name = body.get("name", "")
    note = body.get("note", "")
    new_credits, u = add_ai_credits(uid, delta, name=name, note=note)
    return {"success": True, "uid": uid, "ai_credits": new_credits}

# 9. DOH (DNS-OVER-HTTPS) ENDPOINT & REMOTE CONFIG
MOCK_DOMAINS = [
    "revenuecat.com",
    "api.revenuecat.com",
    "app.revenuecat.com",
    "e.revenuecat.com",
    "firebaseremoteconfig.googleapis.com",
    "firebaseremoteconfigrealtime.googleapis.com",
    "us-central1-locket-4252a.cloudfunctions.net"
]


# =====================================================================
# 5. ASSET DIRECTORIES & AI FILTER ENGINE (INTEGRATED FROM ROOT DNS)
# =====================================================================
REMOTE_CONFIG_FILE = os.path.join(BASE_DIR, "remote_config.json")
OUTPUT_DIR = os.path.join(BASE_DIR, "LocketCloud", "ai-filters")
UPLOAD_FILTER_INPUTS_DIR = os.path.join(BASE_DIR, "LocketCloud", "ai-filter")
STICKERS_DIR = os.path.join(BASE_DIR, "assets", "stickers")
FRAMES_DIR = os.path.join(BASE_DIR, "assets", "frames")
USER_FRAMES_DIR = os.path.join(BASE_DIR, "user_frames")
FILTERS_DIR = os.path.join(BASE_DIR, "assets", "filters")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(USER_FRAMES_DIR, exist_ok=True)
os.makedirs(UPLOAD_FILTER_INPUTS_DIR, exist_ok=True)
os.makedirs(STICKERS_DIR, exist_ok=True)
os.makedirs(FRAMES_DIR, exist_ok=True)
os.makedirs(FILTERS_DIR, exist_ok=True)

AI_FILTER_WORKER_URL = os.environ.get("AI_FILTER_WORKER_URL", "https://filter.mhieu271106.workers.dev").strip().rstrip("/")
AI_FILTER_WORKER_TOKEN = os.environ.get("AI_FILTER_WORKER_TOKEN", "").strip()

AI_FILTER_IDS = {
    "stk_tai_tho",
    "stk_mu_ngu_khoc",
    "stk_jollibee",
    "stk_nak_ve_than",
    "stk_shopee_food",
    "stk_shopeefood",
    "stk_gojo_satoru",
    "stk_cute_zombie",
    "stk_fire_flame",
    "stk_fireworks",
    "stk_fortnite_llama",
    "stk_giant_spider",
    "stk_golden_hour",
    "stk_harry_potter",
    "stk_jungle_leaf",
    "stk_minecraft",
    "stk_nakroth",
    "stk_new_year_2026",
    "stk_ocean_underwater",
    "stk_pirate_hat",
    "stk_rain_storm",
    "stk_rose_flower",
    "stk_shrek_ogre",
    "stk_spooky_ghost",
    "stk_superhero_cape",
    "stk_ufo_alien",
    "stk_volcano_lava",
    "stk_watercolor_art",
    "beard",
    "bunny_ears",
    "cat_ears",
    "sunglasses",
    "crown",
    "sticker_b_nh_lu_n_minh_tu",
}

FILTER_ID_TO_ASSET = {}
FILTER_ID_TO_URL = {}
PHOTOBOOTH_SESSIONS = {}
PHOTOBOOTH_SESSION_TTL = 300


def _image_media_type(path: str) -> str:
    low = (path or "").lower()
    if low.endswith(".webp"):
        return "image/webp"
    if low.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    return "image/png"


def _resolve_asset_candidates(base_dir_list: list[str], rel_or_name: str) -> str | None:
    clean = urllib.parse.unquote(rel_or_name or "").strip("/")
    safe_base = os.path.basename(clean)
    names = [rel_or_name, clean, clean.replace("%403x", "@3x"), clean.replace("@3x", "%403x")]
    if safe_base:
        stem, ext = os.path.splitext(safe_base)
        for cand_ext in (".png", ".webp", ".jpg"):
            if ext.lower() != cand_ext:
                names.append(f"{stem}{cand_ext}")
    for d in base_dir_list:
        for n in names:
            if not n:
                continue
            cand = os.path.join(d, n if "/" in n or "\\" in n else os.path.basename(n))
            if os.path.exists(cand) and os.path.isfile(cand):
                return cand
    return None


@app.get("/assets/frames/{filename:path}")
async def serve_frame_asset(filename: str, request: Request):
    decoded_filename = urllib.parse.unquote(filename)
    frames_dir = os.path.join(BASE_DIR, "assets", "frames")
    stickers_dir = os.path.join(BASE_DIR, "assets", "stickers")
    m = re.search(r'user_([A-Za-z0-9]+)', decoded_filename)
    if m:
        target_uid = m.group(1)
        for uf in (
            f"user_{target_uid}.png",
            f"user_{target_uid}_systemSmall@3x.png",
            f"user_{target_uid}_systemSmall%403x.png",
        ):
            p = os.path.join(frames_dir, uf)
            if os.path.exists(p) and os.path.isfile(p):
                return FileResponse(p, media_type=_image_media_type(p), headers={"Cache-Control": "public, max-age=86400"})
    found = _resolve_asset_candidates([frames_dir, stickers_dir], filename)
    if found:
        return FileResponse(found, media_type=_image_media_type(found), headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(status_code=404, detail="Frame not found")

@app.get("/assets/stickers/{filename:path}")
async def serve_sticker_asset(filename: str, request: Request):
    stickers_dir = os.path.join(BASE_DIR, "assets", "stickers")
    frames_dir = os.path.join(BASE_DIR, "assets", "frames")
    found = _resolve_asset_candidates([stickers_dir, frames_dir], filename)
    if found:
        return FileResponse(found, media_type=_image_media_type(found), headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(status_code=404, detail="Sticker not found")

@app.api_route("/LocketCloud/ai-filters/{filename:path}", methods=["GET", "HEAD"])
@app.api_route("/ai-filters/{filename:path}", methods=["GET", "HEAD"])
@app.api_route("/assets/filters/{filename:path}", methods=["GET", "HEAD"])
@app.api_route("/v0/b/locket-filters/o/{filename:path}", methods=["GET", "HEAD"])
@app.api_route("/v0/b/locket-img/o/{filename:path}", methods=["GET", "HEAD"])
@app.api_route("/static/{filename:path}", methods=["GET", "HEAD"])
async def serve_filter_asset(filename: str):
    clean_sub = filename.strip("/")
    if "ai-filters/" in clean_sub:
        clean_sub = clean_sub.split("ai-filters/")[-1].strip("/")
    if "static/" in clean_sub:
        clean_sub = clean_sub.split("static/")[-1].strip("/")
    decoded = urllib.parse.unquote(clean_sub)
    candidates = [
        os.path.join(OUTPUT_DIR, clean_sub),
        os.path.join(OUTPUT_DIR, decoded),
        os.path.join(BASE_DIR, "LocketCloud", "ai-filters", clean_sub),
        os.path.join(BASE_DIR, "LocketCloud", "ai-filters", decoded),
        os.path.join(FILTERS_DIR, clean_sub),
        os.path.join(FILTERS_DIR, decoded),
        os.path.join(BASE_DIR, "static", clean_sub),
        os.path.join(BASE_DIR, "static", decoded),
    ]
    for p in candidates:
        if p and os.path.exists(p) and os.path.isfile(p):
            mtype = _image_media_type(p)
            return FileResponse(
                p,
                media_type=mtype,
                headers={
                    "Accept-Ranges": "bytes",
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Expose-Headers": "ETag",
                    "Cache-Control": "public, max-age=604800",
                }
            )
    print(f"⚠️ [SERVE ASSET 404] '{clean_sub}' not found in candidates: {candidates}")
    raise HTTPException(status_code=404, detail="Filter asset not found")

@app.api_route("/LocketCloud/ai-filter/{subpath:path}", methods=["GET", "POST", "PUT"])
async def handle_locketcloud_ai_filter(request: Request, subpath: str = ""):
    if request.method == "GET":
        p = os.path.join(UPLOAD_FILTER_INPUTS_DIR, subpath)
        if os.path.exists(p) and os.path.isfile(p):
            mtype = _image_media_type(p)
            return FileResponse(p, media_type=mtype, headers={"Access-Control-Allow-Origin": "*"})
        raise HTTPException(status_code=404, detail="Input photo not found")
    
    body = await request.body()
    today_str = time.strftime("%Y-%m-%d")
    out_dir = os.path.join(UPLOAD_FILTER_INPUTS_DIR, today_str)
    os.makedirs(out_dir, exist_ok=True)
    fn = f"{uuid.uuid4()}.jpeg"
    file_path = os.path.join(out_dir, fn)
    with open(file_path, "wb") as f:
        f.write(body)
    
    host_hdr = request.headers.get("host", "").split(":")[0] or SERVER_DOMAIN_OR_IP
    file_url = f"https://{host_hdr}/LocketCloud/ai-filter/{today_str}/{fn}"
    return JSONResponse({
        "success": True,
        "message": "Image uploaded successfully",
        "data": {
            "url": file_url,
            "path": f"LocketCloud/ai-filter/{today_str}/{fn}",
            "size": len(body)
        }
    })

_FILTER_ALIAS_FILENAMES = {
    "okay_wig": "stk_dio_orange_wig.png",
    "blonde_bleached": "stk_dio_bleached_hair.png",
    "bob_cut": "stk_dio_bob.png",
    "bye_brows": "stk_dio_bye_brows.png",
    "cash_money": "stk_dio_cash.png",
    "disco_lights": "stk_dio_disco.png",
    "looks_maxxing": "stk_dio_looksmaxing.png",
    "cowboy_cowgirl": "asset_cowboy_hat.png",
    "easter_bunney_cutout": "stk_dio_easter_bunny.png",
    "easter_chick_cutout": "stk_dio_easter_chick.png",
    "elf_cutout": "stk_dio_elf.png",
    "santa_cutout": "stk_dio_santa.png",
    "sweet_hearts": "stk_dio_sweat_hearts.png",
    "frame_polaroid": "khung_polaroid.png",
    "frame_vintage_film": "khung_vintage_film.png",
    "frame_cute_hearts": "khung_cute_hearts.png",
    "frame_y2k_cyber": "khung_y2k_cyber.png",
    "frame_doraemon": "frame_khung_doraemon.png",
    "frame_20_10": "khung_20_10_1024x1024_transparent.png",
    "frame_20_11": "khung_20_11_1024x1024.png",
    "20_11": "20-11.png",
    "20-11": "20-11.png",
}

def init_filter_asset_mapping(force: bool = False):
    global FILTER_ID_TO_ASSET, FILTER_ID_TO_URL
    if FILTER_ID_TO_ASSET and not force:
        return
    mapping = {}
    url_map = {}
    rc_path = REMOTE_CONFIG_FILE
    if os.path.exists(rc_path):
        try:
            with open(rc_path, "r", encoding="utf-8") as f:
                rc = json.load(f)
            cfc = json.loads(rc.get("entries", {}).get("camera_filter_config", "{}"))
            for flt in cfc.get("remote_filters", []) or cfc.get("filters", []):
                fid = (flt.get("id") or flt.get("uid") or "").lower().strip()
                overlay = flt.get("overlayImageUrl") or flt.get("overlayImageURL") or flt.get("imageUrl") or flt.get("iconUrl") or ""
                if fid and overlay:
                    url_map[fid] = overlay
                    fn = os.path.basename(overlay.split("?")[0])
                    fn_dec = urllib.parse.unquote(fn)
                    if fn_dec.lower().startswith("icon_"):
                        continue
                    for cand in [fn, fn_dec]:
                        for d in [FRAMES_DIR, STICKERS_DIR]:
                            p = os.path.join(d, cand)
                            if os.path.exists(p):
                                mapping[fid] = p
                                break
                        if fid in mapping:
                            break
        except Exception as e:
            print(f"⚠️ [MAPPING INIT] Error reading rc: {e}")
    FILTER_ID_TO_URL = url_map

    for alias_fid, alias_fn in _FILTER_ALIAS_FILENAMES.items():
        if alias_fid not in mapping:
            for d in (FRAMES_DIR, STICKERS_DIR):
                p = os.path.join(d, alias_fn)
                if os.path.exists(p):
                    mapping[alias_fid] = p
                    break

    _skip_prefixes = ("icon_", "test_", "sontung_20")
    _skip_exact = {"transparent.png", "vinyl_test.png", "out_of_ai_credits.jpg"}
    for d in [STICKERS_DIR, FRAMES_DIR]:
        if os.path.exists(d):
            for fn in os.listdir(d):
                low_fn = fn.lower()
                if low_fn in _skip_exact or low_fn.startswith(_skip_prefixes) or "%" in fn:
                    continue
                if low_fn.endswith((".png", ".jpg", ".webp")):
                    stem = os.path.splitext(fn)[0].lower()
                    full_p = os.path.join(d, fn)
                    if stem not in mapping or low_fn.endswith(".png"):
                        if stem not in mapping:
                            mapping[stem] = full_p
                    for prefix in ["stk_dio_", "stk_", "pb_", "frame_", "khung_", "lut_"]:
                        if stem.startswith(prefix):
                            short = stem[len(prefix):]
                            if short and short not in mapping:
                                mapping[short] = full_p
    FILTER_ID_TO_ASSET = mapping

def apply_face_sticker(img_bytes: bytes, filter_id: str):
    fid = (filter_id or "").lower().strip()
    sticker_path = None
    pos_type = "head"

    init_filter_asset_mapping()
    cand = FILTER_ID_TO_ASSET.get(fid)
    is_frame_only_path = bool(
        cand and "frames" in cand.lower()
        and not any(k in os.path.basename(cand).lower() for k in ("stk_", "asset_", "sticker_"))
    )
    if cand and os.path.exists(cand) and not is_frame_only_path:
        sticker_path = cand
    else:
        for fn in [
            _FILTER_ALIAS_FILENAMES.get(fid, ""),
            f"{fid}.png", f"stk_{fid}.png", f"stk_dio_{fid}.png",
        ]:
            if not fn:
                continue
            for d in (STICKERS_DIR, FRAMES_DIR):
                p = os.path.join(d, fn)
                if os.path.exists(p):
                    sticker_path = p
                    break
            if sticker_path:
                break

    if not sticker_path:
        return None

    scene_wide_keys = (
        "fire_flame", "fireworks", "golden_hour", "jungle_leaf", "ocean_underwater",
        "rain_storm", "volcano_lava", "watercolor_art", "new_year_2026", "slimed",
        "disco", "cash", "sweet_hearts", "superhero_cape", "ufo_alien", "sticker_b_nh_lu_n",
        "lucky_face", "love_bug", "sticker_face",
    )
    if any(k in fid for k in scene_wide_keys):
        pos_type = "overlay"
    elif any(k in fid for k in ["glass", "sunglass", "shades", "gojo", "eyes", "eye", "bye_brows"]):
        pos_type = "eyes"
    elif any(k in fid for k in ["beard", "bearded", "mustache", "chin", "mouth", "rose", "braces", "toothless"]):
        pos_type = "chin"
    elif any(k in fid for k in ["crown", "tiara"]):
        pos_type = "crown"
    else:
        pos_type = "head"

    try:
        from PIL import Image, ImageEnhance
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        img_w, img_h = im.size
        sticker = Image.open(sticker_path).convert("RGBA")

        if pos_type == "overlay":
            resized_ov = sticker.resize((img_w, img_h), Image.Resampling.LANCZOS)
            rgba = im.convert("RGBA")
            rgba.paste(resized_ov, (0, 0), resized_ov)
            im = rgba.convert("RGB")
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=92, optimize=True)
            print(f"✨ [STICKER OVERLAY] '{os.path.basename(sticker_path)}' applied!")
            return out.getvalue()

        faces = []
        try:
            import cv2
            import numpy as np
            np_img = np.array(im)
            gray = cv2.cvtColor(np_img, cv2.COLOR_RGB2GRAY)
            cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            face_cascade = cv2.CascadeClassifier(cascade_path)
            faces = face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(int(img_w * 0.08), int(img_h * 0.08))
            )
        except Exception:
            faces = []

        if len(faces) > 0:
            for (fx, fy, fw, fh) in faces:
                if pos_type == "head":
                    st_w = int(fw * 1.35)
                    st_h = int(st_w * (sticker.height / sticker.width))
                    resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                    pos_x = fx + (fw - st_w) // 2
                    pos_y = fy - int(st_h * 0.72)
                    im.paste(resized_st, (pos_x, pos_y), resized_st)
                elif pos_type == "chin":
                    st_w = int(fw * 0.95)
                    st_h = int(st_w * (sticker.height / sticker.width))
                    resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                    pos_x = fx + (fw - st_w) // 2
                    pos_y = fy + int(fh * 0.48)
                    im.paste(resized_st, (pos_x, pos_y), resized_st)
                elif pos_type == "eyes":
                    st_w = int(fw * 1.10)
                    st_h = int(st_w * (sticker.height / sticker.width))
                    resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                    pos_x = fx + (fw - st_w) // 2
                    pos_y = fy + int(fh * 0.20)
                    im.paste(resized_st, (pos_x, pos_y), resized_st)
                elif pos_type == "crown":
                    st_w = int(fw * 0.92)
                    st_h = int(st_w * (sticker.height / sticker.width))
                    resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                    pos_x = fx + (fw - st_w) // 2
                    pos_y = fy - int(st_h * 0.60)
                    im.paste(resized_st, (pos_x, pos_y), resized_st)
        else:
            if pos_type in ("head", "crown"):
                st_w = int(img_w * 0.55)
                st_h = int(st_w * (sticker.height / sticker.width))
                resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                im.paste(resized_st, ((img_w - st_w) // 2, int(img_h * 0.05)), resized_st)
            elif pos_type == "chin":
                st_w = int(img_w * 0.50)
                st_h = int(st_w * (sticker.height / sticker.width))
                resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                im.paste(resized_st, ((img_w - st_w) // 2, int(img_h * 0.52)), resized_st)
            elif pos_type == "eyes":
                st_w = int(img_w * 0.55)
                st_h = int(st_w * (sticker.height / sticker.width))
                resized_st = sticker.resize((st_w, st_h), Image.Resampling.LANCZOS)
                im.paste(resized_st, ((img_w - st_w) // 2, int(img_h * 0.30)), resized_st)

        im = ImageEnhance.Brightness(im).enhance(1.06)
        im = ImageEnhance.Color(im).enhance(1.18)
        im = ImageEnhance.Contrast(im).enhance(1.12)

        out = io.BytesIO()
        im.save(out, format="JPEG", quality=92, optimize=True)
        print(f"✨ [STICKER APPLIED] Gắn sticker AR '{os.path.basename(sticker_path)}' thành công!")
        return out.getvalue()
    except Exception as e:
        print(f"⚠️ [STICKER ERROR] Lỗi gắn sticker '{filter_id}': {e}")
        return None

def apply_locket_filter(img_bytes: bytes, filter_id: str) -> bytes:
    sticker_res = apply_face_sticker(img_bytes, filter_id)
    if sticker_res is not None:
        return sticker_res

    try:
        from PIL import Image, ImageEnhance, ImageOps
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    except Exception:
        im = Image.new("RGB", (1024, 1024), color=(140, 150, 160))

    fid = (filter_id or "").lower()

    if any(k in fid for k in ["vintage", "retro", "sepia", "1980", "1990", "classic"]):
        r, g, b = im.split()
        r = r.point(lambda i: min(255, int(i * 1.24 + 18)))
        g = g.point(lambda i: min(255, int(i * 1.08 + 8)))
        b = b.point(lambda i: max(0, int(i * 0.72 - 12)))
        im = Image.merge("RGB", (r, g, b))
        im = ImageEnhance.Contrast(im).enhance(1.22)
        im = ImageEnhance.Color(im).enhance(0.92)

    elif any(k in fid for k in ["kodak", "summer", "golden", "amber"]):
        r, g, b = im.split()
        r = r.point(lambda i: min(255, int(i * 1.30 + 15)))
        g = g.point(lambda i: min(255, int(i * 1.10 + 6)))
        b = b.point(lambda i: max(0, int(i * 0.70 - 14)))
        im = Image.merge("RGB", (r, g, b))
        im = ImageEnhance.Color(im).enhance(1.35)
        im = ImageEnhance.Contrast(im).enhance(1.25)

    elif any(k in fid for k in ["film", "cinema", "gamma", "life_gamma", "teal"]):
        r, g, b = im.split()
        r = r.point(lambda i: min(255, int(i * 1.28 + 12 if i > 110 else i * 0.80)))
        g = g.point(lambda i: min(255, int(i * 1.04 if i > 110 else i * 1.10 + 10)))
        b = b.point(lambda i: min(255, int(i * 0.70 if i > 110 else i * 1.32 + 25)))
        im = Image.merge("RGB", (r, g, b))
        im = ImageEnhance.Contrast(im).enhance(1.30)
        im = ImageEnhance.Color(im).enhance(1.22)

    out = io.BytesIO()
    im.save(out, format="JPEG", quality=92, optimize=True)
    return out.getvalue()

PHOTOBOOTH_SLOT_CACHE = {}

def detect_photobooth_slots(asset_path: str) -> list:
    """Phát hiện tọa độ chuẩn hóa các ô trống (alpha < 128, diện tích >= 5%) trong khung Photobooth."""
    if not asset_path or not os.path.exists(asset_path):
        return []
    if asset_path in PHOTOBOOTH_SLOT_CACHE:
        return PHOTOBOOTH_SLOT_CACHE[asset_path]

    from PIL import Image
    from collections import deque

    try:
        im = Image.open(asset_path).convert("RGBA")
        sw, sh = 180, 180
        small = im.resize((sw, sh), Image.Resampling.NEAREST)
        px = small.getchannel("A").load()
        vis = [[False] * sw for _ in range(sh)]
        slots = []
        for y in range(sh):
            for x in range(sw):
                if px[x, y] < 128 and not vis[y][x]:
                    q = deque([(x, y)])
                    vis[y][x] = True
                    cnt = 0
                    minx = maxx = x
                    miny = maxy = y
                    while q:
                        cx, cy = q.popleft()
                        cnt += 1
                        if cx < minx: minx = cx
                        if cx > maxx: maxx = cx
                        if cy < miny: miny = cy
                        if cy > maxy: maxy = cy
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < sw and 0 <= ny < sh and not vis[ny][nx] and px[nx, ny] < 128:
                                vis[ny][nx] = True
                                q.append((nx, ny))
                    area_pct = cnt / (sw * sh) * 100.0
                    spans_outer_edge = (minx == 0 and maxx == sw - 1) or (miny == 0 and maxy == sh - 1)
                    if area_pct >= 5.0 and not spans_outer_edge:
                        x0, y0 = minx / sw, miny / sh
                        x1, y1 = (maxx + 1) / sw, (maxy + 1) / sh
                        slots.append((x0, y0, x1, y1))

        # Sắp xếp thứ tự tự nhiên: trái -> phải, trên -> dưới (ưu tiên hàng trên y_center < 0.5)
        slots.sort(key=lambda b: (int(((b[1] + b[3]) * 0.5) * 2.0), (b[0] + b[2]) * 0.5))
    except Exception as e:
        print(f"⚠️ [PHOTOBOOTH SLOTS] Lỗi quét khung '{asset_path}': {e}")
        slots = []

    PHOTOBOOTH_SLOT_CACHE[asset_path] = slots
    return slots

def render_photobooth_multishot(img_bytes: bytes, asset_path: str, fid_key: str, client_key: str = "", photo_url: str = "") -> bytes | None:
    """
    Cơ chế Photobooth nhiều ô: mỗi lần chụp xong + bấm hủy trên Locket vẫn giữ ảnh vào ô tiếp theo.
    Khi đủ số ô (ví dụ 4/4), ghép đủ 4 ảnh khác nhau vào khung và reset bộ đệm cho lượt chụp mới.
    """
    slots = detect_photobooth_slots(asset_path)
    if len(slots) < 2:
        return None

    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import io

    now = time.time()
    sess_key = f"{client_key or 'default'}:{fid_key}"
    sess = PHOTOBOOTH_SESSIONS.get(sess_key)

    is_duplicate_retry = bool(
        sess and photo_url and photo_url == sess.get("last_photo_url") and (now - sess.get("updated_at", 0)) < 3.0
    )

    if not is_duplicate_retry:
        if (not sess) or ((now - sess.get("updated_at", 0)) > PHOTOBOOTH_SESSION_TTL) or sess.get("completed"):
            sess = {"photos": [], "updated_at": now, "completed": False, "last_photo_url": ""}
            PHOTOBOOTH_SESSIONS[sess_key] = sess
        sess["photos"].append(img_bytes)
        sess["updated_at"] = now
        sess["last_photo_url"] = photo_url or ""

    photos = sess["photos"]
    total = len(slots)
    step = len(photos)

    overlay = Image.open(asset_path).convert("RGBA")
    cw, ch = overlay.size
    canvas = Image.new("RGBA", (cw, ch), (24, 24, 28, 255))
    draw = ImageDraw.Draw(canvas)

    try:
        font = ImageFont.truetype("arial.ttf", max(28, cw // 20))
        font_sub = ImageFont.truetype("arial.ttf", max(18, cw // 32))
    except Exception:
        font = ImageFont.load_default()
        font_sub = font

    pad = 0.015
    for idx, (x0, y0, x1, y1) in enumerate(slots):
        px0 = max(0, int((x0 - pad) * cw))
        py0 = max(0, int((y0 - pad) * ch))
        px1 = min(cw, int((x1 + pad) * cw))
        py1 = min(ch, int((y1 + pad) * ch))
        sw, sh = max(1, px1 - px0), max(1, py1 - py0)

        if idx < step:
            try:
                slot_im = ImageOps.exif_transpose(Image.open(io.BytesIO(photos[idx]))).convert("RGBA")
                fitted = ImageOps.fit(slot_im, (sw, sh), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
                canvas.paste(fitted, (px0, py0))
            except Exception as se:
                print(f"⚠️ [PHOTOBOOTH SLOT {idx+1}] Lỗi ảnh: {se}")
        else:
            # Placeholder cho các ô chưa chụp: màu tối sang trọng + viền nét đứt/mảnh + hiển thị số ô
            try:
                slot_bg = Image.new("RGBA", (sw, sh), (28, 30, 38, 255))
                slot_draw = ImageDraw.Draw(slot_bg)
                slot_draw.rectangle([6, 6, sw - 7, sh - 7], outline=(60, 65, 80, 200), width=2)
                text_main = f"Ô {idx + 1}"
                text_sub = "Chờ chụp tiếp..."

                try:
                    tb = slot_draw.textbbox((0, 0), text_main, font=font)
                    tw, th = tb[2] - tb[0], tb[3] - tb[1]
                    tx = (sw - tw) // 2
                    ty = (sh - th) // 2 - 14
                    slot_draw.text((tx, ty), text_main, fill=(210, 215, 230, 240), font=font)

                    tb_s = slot_draw.textbbox((0, 0), text_sub, font=font_sub)
                    tw_s, th_s = tb_s[2] - tb_s[0], tb_s[3] - tb_s[1]
                    tx_s = (sw - tw_s) // 2
                    ty_s = ty + th + 10
                    slot_draw.text((tx_s, ty_s), text_sub, fill=(130, 135, 150, 200), font=font_sub)
                except Exception:
                    slot_draw.text((sw // 3, sh // 2), text_main, fill=(210, 215, 230, 240))

                canvas.paste(slot_bg, (px0, py0))
            except Exception:
                draw.rectangle([px0, py0, px1, py1], fill=(28, 30, 38, 255))

    canvas.paste(overlay, (0, 0), overlay)

    if step >= total:
        sess["completed"] = True
        print(f"🎞️ [PHOTOBOOTH COMPLETE] '{sess_key}': Đủ {step}/{total} ảnh -> Ghép 4 ô hoàn chỉnh & reset cho lượt sau!")
    else:
        print(f"🎞️ [PHOTOBOOTH SLOT SAVED] '{sess_key}': Đã lưu ô {step}/{total} (bấm hủy để chụp ô {step + 1}/{total})")

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="JPEG", quality=92, optimize=True)
    return out.getvalue()

def render_filter_image(img_bytes: bytes, filter_id: str, client_key: str = "", photo_url: str = "") -> bytes:
    init_filter_asset_mapping()
    from PIL import Image, ImageOps
    import io

    fid = (filter_id or "").lower().strip()
    asset_path = None
    is_private_user_frame = False
    if fid.startswith("uframe_"):
        cand_uid = client_key if os.path.isdir(os.path.join(USER_FRAMES_DIR, str(client_key))) else _find_uid_by_ip(str(client_key))
        if cand_uid:
            priv_path = os.path.join(USER_FRAMES_DIR, cand_uid, f"{fid}.png")
            if os.path.exists(priv_path):
                asset_path = priv_path
                is_private_user_frame = True

    if not asset_path:
        asset_path = FILTER_ID_TO_ASSET.get(fid)

    if not asset_path:
        for cand in [
            _FILTER_ALIAS_FILENAMES.get(fid, ""),
            f"{fid}.png", f"{fid}.webp", f"pb_{fid}.png", f"khung_{fid}.png",
            f"frame_{fid}.png", f"stk_{fid}.png", f"stk_dio_{fid}.png",
        ]:
            if not cand:
                continue
            for d in [FRAMES_DIR, STICKERS_DIR]:
                p = os.path.join(d, cand)
                if os.path.exists(p):
                    asset_path = p
                    break
            if asset_path:
                break

    # Auto download asset if not present locally
    if not asset_path:
        dl_url = FILTER_ID_TO_URL.get(fid)
        if dl_url and dl_url.startswith("http"):
            try:
                fn = urllib.parse.unquote(os.path.basename(dl_url.split("?")[0])) or f"{fid}.png"
                target_dir = STICKERS_DIR if ("sticker" in dl_url.lower() or "stk_" in fn.lower()) else FRAMES_DIR
                os.makedirs(target_dir, exist_ok=True)
                local_p = os.path.join(target_dir, fn)
                r_dl = requests.get(dl_url, timeout=6, headers={"User-Agent": "Locket/1.144.0"})
                if r_dl.status_code == 200 and len(r_dl.content) > 100:
                    with open(local_p, "wb") as f_dl:
                        f_dl.write(r_dl.content)
                    asset_path = local_p
                    FILTER_ID_TO_ASSET[fid] = local_p
                    print(f"📥 [LOCAL AUTO-DOWNLOAD ASSET] Đã tải '{fn}' ({len(r_dl.content)} bytes)")
            except Exception as dl_ex:
                print(f"⚠️ [LOCAL ASSET DOWNLOAD ERR]: {dl_ex}")

    try:
        base_img = ImageOps.exif_transpose(Image.open(io.BytesIO(img_bytes))).convert("RGBA")
    except Exception:
        base_img = Image.new("RGBA", (1080, 1080), (220, 220, 220, 255))

    def _encode_rgb_jpg(pil_im: Image.Image) -> bytes:
        out_buf = io.BytesIO()
        pil_im.convert("RGB").save(out_buf, format="JPEG", quality=92, optimize=True)
        return out_buf.getvalue()

    # 1. Spotify Music Overlays
    if fid in getattr(ai_filter_engine, "SPOTIFY_TRACKS", {}):
        try:
            res_im = ai_filter_engine.render_spotify_overlay(base_img.convert("RGB"), fid, FRAMES_DIR)
            return _encode_rgb_jpg(res_im)
        except Exception as sp_ex:
            print(f"⚠️ [SPOTIFY RENDER ERR] '{fid}': {sp_ex}")

    # 2. Idol Selfie Photoism Overlays
    if fid in getattr(ai_filter_engine, "IDOL_REGISTRY", {}):
        try:
            res_im = ai_filter_engine.render_idol_selfie(base_img.convert("RGB"), fid, FRAMES_DIR)
            return _encode_rgb_jpg(res_im)
        except Exception as id_ex:
            print(f"⚠️ [IDOL RENDER ERR] '{fid}': {id_ex}")

    # 3. Faceless Doodle Expressions
    doodle_expr_map = {
        "stk_dio_faceless_doodle": "neutral",
        "faceless_doodle": "neutral",
        "stk_dio_doodle_smile": "smile",
        "stk_dio_doodle_sad": "sad",
        "stk_dio_doodle_surprise": "surprise",
        "stk_dio_doodle_wink": "wink",
    }
    if fid in doodle_expr_map:
        try:
            res_im = ai_filter_engine.render_faceless_doodle(base_img.convert("RGB"), expression=doodle_expr_map[fid])
            return _encode_rgb_jpg(res_im)
        except Exception as dd_ex:
            print(f"⚠️ [DOODLE RENDER ERR] '{fid}': {dd_ex}")

    # 4. AI_STYLES & LUT Color Grading Presets
    if fid in getattr(ai_filter_engine, "AI_STYLES", {}) or fid.startswith(("lut_", "tone_")):
        try:
            res_im = ai_filter_engine.apply_dynamic_lut_pil(base_img.convert("RGB"), fid)
            return _encode_rgb_jpg(res_im)
        except Exception as lut_ex:
            print(f"⚠️ [LUT RENDER ERR] '{fid}': {lut_ex}")

    img_w, img_h = base_img.size
    asset_base = os.path.basename(asset_path).lower() if asset_path else ""
    is_frame = is_private_user_frame or bool(
        asset_path and os.path.normpath(FRAMES_DIR).lower() in os.path.normpath(asset_path).lower()
        and not asset_base.startswith(("stk_", "icon_", "asset_"))
    )

    if is_frame and asset_path and os.path.exists(asset_path):
        # Face-swap ghep mat cutout frames (Cat Burger, Shark Superman, etc.)
        if fid in getattr(ai_filter_engine, "GHEPMAT_FACE_SLOT", {}):
            try:
                frame_rgba = Image.open(asset_path).convert("RGBA")
                swapped = ai_filter_engine.render_face_swap(base_img.convert("RGB"), frame_rgba, fid)
                return _encode_rgb_jpg(swapped)
            except Exception as fs_ex:
                print(f"⚠️ [FACE SWAP ERR] '{fid}': {fs_ex}")

        multi_bytes = render_photobooth_multishot(
            img_bytes, asset_path, fid, client_key=client_key, photo_url=photo_url
        )
        if multi_bytes is not None:
            return multi_bytes

    applied_ar = False
    if not is_frame:
        try:
            filtered_bytes = apply_locket_filter(img_bytes, fid)
            if filtered_bytes:
                base_img = Image.open(io.BytesIO(filtered_bytes)).convert("RGBA")
                img_w, img_h = base_img.size
                applied_ar = True
        except Exception:
            pass

    if not applied_ar and asset_path and os.path.exists(asset_path):
        try:
            overlay = Image.open(asset_path).convert("RGBA")
            overlay_resized = overlay.resize((img_w, img_h), Image.Resampling.LANCZOS)
            base_img.paste(overlay_resized, (0, 0), overlay_resized)
        except Exception as oe:
            print(f"⚠️ [OVERLAY ERROR]: {oe}")

    return _encode_rgb_jpg(base_img)

async def call_ai_filter_worker(raw_img_bytes: bytes, filter_id: str, custom_prompt: str = "") -> bytes | None:
    try:
        if "gemini_filter" in globals() and hasattr(gemini_filter, "call_kira_ai_image"):
            prompts_dict = getattr(gemini_filter, "LOCKET_FILTER_PROMPTS", {})
            prompt = custom_prompt or prompts_dict.get(filter_id, f"Apply high quality photo filter {filter_id} on the person")
            ai_bytes = await gemini_filter.call_kira_ai_image(prompt, image_bytes=raw_img_bytes, filter_id=filter_id)
            if ai_bytes and len(ai_bytes) > 200:
                print(f"🤖 [KIRA DIRECT SUCCESS] '{filter_id}' -> {len(ai_bytes)} bytes")
                return ai_bytes
    except Exception as k_ex:
        print(f"⚠️ [KIRA DIRECT ERR]: {k_ex}")

    import httpx
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as cl:
            data = {"filter_id": filter_id}
            if custom_prompt:
                data["prompt"] = custom_prompt
            files = {"image": ("photo.jpg", raw_img_bytes, "image/jpeg")}
            headers = {"X-Admin-Token": AI_FILTER_WORKER_TOKEN} if AI_FILTER_WORKER_TOKEN else {}
            r = await cl.post(f"{AI_FILTER_WORKER_URL}/generateFilteredImage", data=data, files=files, headers=headers)
            if r.status_code == 200:
                payload = r.json()
                out_url = payload.get("outputUrl") or payload.get("url") or ""
                if out_url:
                    if out_url.startswith("/"):
                        out_url = f"{AI_FILTER_WORKER_URL}{out_url}"
                    r_img = await cl.get(out_url, timeout=20.0)
                    if r_img.status_code == 200 and len(r_img.content) > 200:
                        return r_img.content
    except Exception as ex:
        print(f"⚠️ [AI WORKER FALLBACK] '{filter_id}': {ex}")
    return None

def _save_rendered_filter_bytes(rendered_bytes: bytes, filter_id: str, is_png: bool = False, request: Request = None) -> str:
    clean_fid = re.sub(r'[^a-zA-Z0-9_-]', '_', filter_id or "filter")
    ext = "png" if is_png else "jpg"
    out_fn = f"filter_{uuid.uuid4().hex[:10]}_{clean_fid}.{ext}"
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(os.path.join(OUTPUT_DIR, out_fn), "wb") as f:
        f.write(rendered_bytes)
    try:
        os.makedirs(FILTERS_DIR, exist_ok=True)
        with open(os.path.join(FILTERS_DIR, out_fn), "wb") as f2:
            f2.write(rendered_bytes)
    except Exception:
        pass
    try:
        static_dir = os.path.join(BASE_DIR, "static")
        os.makedirs(static_dir, exist_ok=True)
        with open(os.path.join(static_dir, out_fn), "wb") as f3:
            f3.write(rendered_bytes)
    except Exception:
        pass

    req_host = ""
    if request:
        req_host = request.headers.get("host") or ""
    if req_host and any(req_host.startswith(p) for p in ("192.168.", "10.", "172.", "127.", "localhost")):
        return f"http://{req_host}/ai-filters/{out_fn}"

    if SERVER_DOMAIN_OR_IP and any(SERVER_DOMAIN_OR_IP.startswith(p) for p in ("192.168.", "10.", "172.")):
        port = int(os.environ.get("PORT", 8080))
        return f"http://{SERVER_DOMAIN_OR_IP}:{port}/ai-filters/{out_fn}"

    return f"https://us-central1-locket-4252a.cloudfunctions.net/ai-filters/{out_fn}"

async def handle_generate_filtered_image(request: Request):
    import json, re, httpx
    body_bytes = await request.body()
    body_str = body_bytes.decode("utf-8", errors="ignore") if body_bytes else ""

    req_body = {}
    if body_str:
        try:
            req_body = json.loads(body_str)
        except Exception:
            req_body = {}

    photo_url = req_body.get("imageUrl") or req_body.get("image_url") or req_body.get("inputUrl") or req_body.get("input_url") or req_body.get("url") or req_body.get("downloadUrl") or req_body.get("download_url") or req_body.get("photo_url") or req_body.get("photoUrl") or ""
    if not photo_url and isinstance(req_body.get("data"), dict):
        d = req_body["data"]
        photo_url = d.get("imageUrl") or d.get("image_url") or d.get("url") or d.get("inputUrl") or d.get("input_url") or d.get("downloadUrl") or d.get("download_url") or d.get("photo_url") or d.get("photoUrl") or ""

    if not photo_url and body_str:
        m = (
            re.search(r'https?://[^\s"<>]+\.(?:jpg|jpeg|png|webp)', body_str, re.IGNORECASE) or
            re.search(r'https?://firebasestorage\.googleapis\.com/[^\s"<>]+', body_str, re.IGNORECASE)
        )
        if m:
            photo_url = m.group(0).replace(chr(92), '')

    filter_id = req_body.get("filter_id") or req_body.get("filterId") or req_body.get("filter") or req_body.get("id") or req_body.get("name") or ""
    if not filter_id and isinstance(req_body.get("data"), dict):
        d = req_body["data"]
        filter_id = d.get("filter_id") or d.get("filterId") or d.get("filter") or d.get("uid") or d.get("id") or d.get("name") or ""

    if not filter_id and body_str:
        fm = re.search(r'(?:filter_id|filterId|filter|id|name)"?\s*:\s*"([^"]+)"', body_str)
        if fm:
            filter_id = fm.group(1)

    if not filter_id and request.query_params:
        filter_id = request.query_params.get("filter_id") or request.query_params.get("id") or ""

    client_ip = _get_client_ip(request)
    jwt_uid = _extract_uid_from_auth_header(request) or (request.headers.get("x-firebase-instance-id") or "").strip()
    body_uid = req_body.get("userId") or req_body.get("user_id") or req_body.get("uid") or (req_body.get("data") or {}).get("userId") or ""
    client_uid = jwt_uid or (body_uid if _is_real_locket_uid(str(body_uid)) else "") or _find_uid_by_ip(client_ip) or ""
    if jwt_uid and _is_real_locket_uid(jwt_uid) and client_ip:
        CLIENT_IP_TO_UID[client_ip] = jwt_uid
    req_prompt = str(req_body.get("prompt") or (req_body.get("data") or {}).get("prompt") or "").strip()

    expire_overdue_users()
    db_chk = load_users_db()
    if db_chk.get("config", {}).get("mode", "whitelist_only") == "whitelist_only":
        chk_uid = client_uid or body_uid or ""
        u_chk = db_chk.get("users", {}).get(chk_uid) if chk_uid else None
        if not u_chk or u_chk.get("status") != "active":
            print(f"🚫 [FILTER BLOCKED] IP {client_ip} (User '{chk_uid}') chưa kích hoạt hoặc đã hết hạn!")
            return JSONResponse({"result": {"outputUrl": photo_url or "", "is_gold": False, "requires_gold": True, "status": 200}, "outputUrl": photo_url or "", "is_gold": False, "requires_gold": True, "status": 200}, status_code=200)

    print(f"📸 [GENERATE FILTER] IP {client_ip} -> Filter: '{filter_id}', Photo: {str(photo_url)[:60]}...")

    final_out = photo_url or ""
    if photo_url:
        raw_img_bytes = None
        try:
            parsed_photo = urllib.parse.urlparse(photo_url)
            if "/LocketCloud/ai-filter/" in parsed_photo.path:
                rel_sub = parsed_photo.path.split("/LocketCloud/ai-filter/", 1)[-1].lstrip("/")
                cand_local = os.path.join(UPLOAD_FILTER_INPUTS_DIR, rel_sub)
                if os.path.exists(cand_local) and os.path.isfile(cand_local):
                    with open(cand_local, "rb") as f_loc:
                        raw_img_bytes = f_loc.read()
            elif "/ai-filters/" in parsed_photo.path:
                rel_sub = parsed_photo.path.split("/ai-filters/", 1)[-1].lstrip("/")
                cand_local = os.path.join(OUTPUT_DIR, rel_sub)
                if os.path.exists(cand_local) and os.path.isfile(cand_local):
                    with open(cand_local, "rb") as f_loc:
                        raw_img_bytes = f_loc.read()
            if not raw_img_bytes:
                async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as cl:
                    r = await cl.get(photo_url, headers={"User-Agent": "Locket/1.144.0"})
                    if r.status_code == 200:
                        raw_img_bytes = r.content
        except Exception as dl_err:
            print(f"⚠️ [DOWNLOAD PHOTO ERROR]: {dl_err}")

        if raw_img_bytes:
            try:
                rendered_bytes = None
                clean_fid = str(filter_id or "").lower().strip()
                kira_prompts = getattr(gemini_filter, "LOCKET_FILTER_PROMPTS", {}) if ("gemini_filter" in globals() and gemini_filter) else {}
                local_direct_prefixes = ("spotify_", "idol_", "lut_", "tone_", "pb_", "frame_", "khung_", "photobooth_", "uframe_")
                is_local_direct = (
                    clean_fid in getattr(ai_filter_engine, "SPOTIFY_TRACKS", {})
                    or clean_fid in getattr(ai_filter_engine, "IDOL_REGISTRY", {})
                    or clean_fid.startswith(local_direct_prefixes)
                )
                is_ai_filter = (
                    not is_local_direct
                    and (clean_fid in AI_FILTER_IDS or clean_fid.startswith(("ai_", "custom_ai_")) or "custom" in clean_fid or clean_fid in kira_prompts)
                )
                db_mode = db_chk.get("config", {}).get("mode", "whitelist_only")

                # KIỂM TRA LƯỢT DÙNG NẾU LÀ TÍNH NĂNG AI (khi chạy chế độ whitelist_only)
                if is_ai_filter:
                    target_uid = client_uid or req_body.get("userId") or req_body.get("user_id") or req_body.get("uid") or (req_body.get("data") or {}).get("userId") or (req_body.get("data") or {}).get("user_id") or (req_body.get("data") or {}).get("uid") or client_ip
                    credits_left = get_ai_credits(target_uid)
                    if db_mode != "all_active":
                        print(f"🔍 [AI FILTER CHECK] User '{target_uid}' (IP: {client_ip}) -> Lượt AI: {credits_left}")
                    if db_mode == "whitelist_only" and credits_left <= 0:
                        print(f"⛔ [AI FILTER BLOCKED] User '{target_uid}' hết lượt AI (0 lượt) -> Trả về thông báo mua thêm lượt!")
                        final_out = get_out_of_ai_credits_url(request)
                        resp_data = {
                            "result": {
                                "outputUrl": final_out,
                                "output_url": final_out,
                                "url": final_out,
                                "imageUrl": final_out,
                                "image_url": final_out,
                                "status": 200,
                                "is_gold": True,
                                "is_locked": False,
                                "requires_gold": False,
                                "unlocked": True,
                                "message": "Bạn đã hết lượt dùng Filter AI. Vui lòng liên hệ Admin để mua thêm lượt!",
                                "data": {
                                    "outputUrl": final_out,
                                    "output_url": final_out,
                                    "url": final_out,
                                    "imageUrl": final_out,
                                    "image_url": final_out
                                }
                            },
                            "outputUrl": final_out,
                            "output_url": final_out,
                            "url": final_out,
                            "imageUrl": final_out,
                            "image_url": final_out,
                            "status": 200,
                            "is_gold": True,
                            "is_locked": False,
                            "requires_gold": False,
                            "unlocked": True,
                            "message": "Bạn đã hết lượt dùng Filter AI. Vui lòng liên hệ Admin để mua thêm lượt!",
                            "data": {
                                "outputUrl": final_out,
                                "output_url": final_out,
                                "url": final_out,
                                "imageUrl": final_out,
                                "image_url": final_out
                            }
                        }
                        return JSONResponse(resp_data, status_code=200, headers={"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"})

                    # Gọi AI worker (nếu có lượt hoặc chế độ all_active); nếu Kira offline sẽ rơi xuống local PIL engine
                    if credits_left > 0 or db_mode == "all_active":
                        rendered_bytes = await call_ai_filter_worker(raw_img_bytes, filter_id, custom_prompt=req_prompt)
                        if rendered_bytes and credits_left > 0 and db_mode == "whitelist_only":
                            consume_ai_credit(target_uid, 1)
                            rem = get_ai_credits(target_uid)
                            print(f"✨ [AI FILTER SUCCESS] Đã trừ 1 lượt AI cho '{target_uid}'. Lượt còn lại: {rem}")

                # Các tính năng không dùng AI (Photobooth 2-4 ô, khung, màu, sticker) -> Dùng thoải mái không giới hạn
                if not rendered_bytes:
                    rendered_bytes = render_filter_image(
                        raw_img_bytes, filter_id, client_key=client_uid or client_ip, photo_url=str(photo_url or "")
                    )
                final_out = _save_rendered_filter_bytes(
                    rendered_bytes,
                    filter_id,
                    is_png=rendered_bytes.startswith(b"\x89PNG") if is_ai_filter else False,
                    request=request,
                )
                print(f"✨ [RENDER COMPLETE] Filter '{filter_id}' -> {final_out}")
            except Exception as re_err:
                print(f"⚠️ [RENDER ERROR]: {re_err}")
                final_out = photo_url

    resp_data = {
        "result": {
            "outputUrl": final_out,
            "output_url": final_out,
            "url": final_out,
            "imageUrl": final_out,
            "image_url": final_out,
            "status": 200,
            "is_gold": True,
            "is_locked": False,
            "requires_gold": False,
            "unlocked": True,
            "data": {
                "outputUrl": final_out,
                "output_url": final_out,
                "url": final_out,
                "imageUrl": final_out,
                "image_url": final_out
            }
        },
        "outputUrl": final_out,
        "output_url": final_out,
        "url": final_out,
        "imageUrl": final_out,
        "image_url": final_out,
        "is_gold": True,
        "is_locked": False,
        "requires_gold": False,
        "unlocked": True,
        "status": 200
    }
    return JSONResponse(resp_data, status_code=200, headers={"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"})

@app.api_route("/getFilters", methods=["GET", "POST"])
@app.api_route("/v1/getFilters", methods=["GET", "POST"])
@app.api_route("/getFilters/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/v1/getFilters/{subpath:path}", methods=["GET", "POST"])
async def route_get_filters(request: Request, subpath: str = ""):
    expire_overdue_users()
    all_fids = []
    flist = []
    client_ip = _get_client_ip(request)
    jwt_uid = _extract_uid_from_auth_header(request)
    if jwt_uid and client_ip:
        CLIENT_IP_TO_UID[client_ip] = jwt_uid
    req_uid = jwt_uid or _find_uid_by_ip(client_ip)
    db_chk = load_users_db()
    if db_chk.get("config", {}).get("mode", "whitelist_only") == "whitelist_only":
        u_chk = db_chk.get("users", {}).get(req_uid) if req_uid else None
        if not u_chk or u_chk.get("status") != "active":
            return JSONResponse({"result": {"filters": [], "createdFilters": [], "friendFilters": [], "status": 200}, "filters": [], "createdFilters": [], "friendFilters": [], "status": 200}, status_code=200)
    if os.path.exists(REMOTE_CONFIG_FILE):
        try:
            with open(REMOTE_CONFIG_FILE, "r", encoding="utf-8") as f:
                rc = json.load(f)
            cfc = json.loads(rc.get("entries", {}).get("camera_filter_config", "{}"))
            if req_uid:
                _inject_user_custom_frames_into_cfc(req_uid, cfc)
            flist = cfc.get("filters") or cfc.get("remoteFilters") or cfc.get("remote_filters") or []
            seen = set()
            for flt in flist:
                fid = flt.get("id") if isinstance(flt, dict) else str(flt)
                if fid and fid not in seen:
                    seen.add(fid)
                    all_fids.append(fid)
            for fid in cfc.get("pickerFilters", []) or cfc.get("picker_filters", []):
                fid = str(fid)
                if fid and fid not in seen:
                    seen.add(fid)
                    all_fids.append(fid)
        except Exception as e:
            print(f"⚠️ Error getFilters: {e}")

    return JSONResponse({
        "result": {"filters": all_fids, "createdFilters": flist, "data": {"filters": all_fids, "createdFilters": flist}, "friendFilters": [], "status": 200},
        "filters": all_fids,
        "createdFilters": flist,
        "data": {"filters": all_fids, "createdFilters": flist},
        "friendFilters": [],
        "status": 200
    }, status_code=200, headers={"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"})

@app.api_route("/generateFilteredImage", methods=["GET", "POST"])
@app.api_route("/v1/generateFilteredImage", methods=["GET", "POST"])
@app.api_route("/generateFilter", methods=["GET", "POST"])
@app.api_route("/applyFilter", methods=["GET", "POST"])
@app.api_route("/v1/applyFilter", methods=["GET", "POST"])
@app.api_route("/applyFilter/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/v1/applyFilter/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/tryFilter", methods=["GET", "POST"])
@app.api_route("/v1/tryFilter", methods=["GET", "POST"])
@app.api_route("/tryFilter/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/v1/tryFilter/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/selectFilter", methods=["GET", "POST"])
@app.api_route("/v1/selectFilter", methods=["GET", "POST"])
@app.api_route("/selectFilter/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/v1/selectFilter/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/filterMoment", methods=["GET", "POST"])
@app.api_route("/v1/filterMoment", methods=["GET", "POST"])
@app.api_route("/filterMoment/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/v1/filterMoment/{subpath:path}", methods=["GET", "POST"])
@app.api_route("/createFilterMoment", methods=["GET", "POST"])
@app.api_route("/v1/createFilterMoment", methods=["GET", "POST"])
@app.api_route("/aiFilter", methods=["GET", "POST"])
@app.api_route("/v1/filters/apply", methods=["GET", "POST"])
@app.api_route("/v1/filters/{filter_id:path}", methods=["GET", "POST"])
@app.api_route("/api/filter", methods=["GET", "POST"])
@app.api_route("/api/filters/{filter_id:path}", methods=["GET", "POST"])
@app.api_route("/v1/camera/filter", methods=["GET", "POST"])
@app.api_route("/v1/camera/filters", methods=["GET", "POST"])
@app.api_route("/v1/camera/filters/{filter_id:path}", methods=["GET", "POST"])
@app.api_route("/v2/camera/filter", methods=["GET", "POST"])
@app.api_route("/v2/camera/filters", methods=["GET", "POST"])
@app.api_route("/v2/filters/apply", methods=["GET", "POST"])
@app.api_route("/v2/filters/{filter_id:path}", methods=["GET", "POST"])
@app.api_route("/filters", methods=["GET", "POST"])
@app.api_route("/v1/filters", methods=["GET", "POST"])
@app.api_route("/filters/{filter_id:path}", methods=["GET", "POST"])
async def route_filter_apply_all(request: Request, filter_id: str = "", subpath: str = ""):
    return await handle_generate_filtered_image(request)

def handle_locket_filter_relay(method: str, path: str, raw_target: str, headers: dict, body: bytes, target_host: str = SERVER_DOMAIN_OR_IP):
    # Relay wrapper for background tasks if needed
    return None

# =====================================================================
# 6. FIREBASE REMOTE CONFIG MOCK (SERVES DIRECT REMOTE_CONFIG.JSON)
# =====================================================================
@app.api_route("/v1/projects/{project_id}/namespaces/{subpath:path}", methods=["GET", "POST"])
async def mock_firebase_remote_config(request: Request, project_id: str = "", subpath: str = ""):
    client_ip = _get_client_ip(request)
    jwt_uid = _extract_uid_from_auth_header(request)
    uid = jwt_uid or CLIENT_IP_TO_UID.get(client_ip)

    # Firebase Remote Config Realtime SSE keep-alive: flush ngay và chống client reconnect 1s
    if "stream" in subpath:
        async def sse_event_stream():
            try:
                yield b": keep-alive\n\n"
                while True:
                    await asyncio.sleep(45)
                    yield b": keep-alive\n\n"
            except asyncio.CancelledError:
                pass
        return StreamingResponse(
            sse_event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )

    is_allowed = False
    if uid and _is_real_locket_uid(uid):
        is_allowed, _ = check_and_update_user(uid, client_ip)
    else:
        expire_overdue_users()
        db = load_users_db()
        mode = db.get("config", {}).get("mode", "whitelist_only")
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        matched_uid = None
        for u_id, u_info in db.get("users", {}).items():
            if u_info.get("status") == "active" and (u_info.get("last_ip") == client_ip or u_info.get("bound_ip") == client_ip):
                exp_dt = parse_datetime_safe(u_info.get("expires_at", ""))
                if exp_dt and now_utc > exp_dt:
                    continue
                matched_uid = u_id
                break
        if matched_uid:
            is_allowed = True
            uid = matched_uid
            if client_ip:
                CLIENT_IP_TO_UID[client_ip] = matched_uid
        else:
            uid = None
            is_allowed = (mode == "all_active") and not is_ip_blocked(client_ip)

    raw_data = None
    if os.path.exists(REMOTE_CONFIG_FILE):
        try:
            with open(REMOTE_CONFIG_FILE, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
        except Exception as e:
            print(f"Lỗi đọc remote_config.json: {e}")

    if is_allowed and raw_data:
        print(f"🔥 [MOCK REMOTE CONFIG] ({request.method} {subpath}) User '{uid}' (IP: {client_ip}) [ACTIVE] -> Kích hoạt Gold & Filter đầy đủ!")
        raw_data.pop("error", None)
        raw_data["templateVersion"] = str(int(time.time() * 1000))
        raw_data["state"] = "UPDATE"
        raw_data["appName"] = "com.locket.Locket"
        entries = raw_data.setdefault("entries", {})
        entries["cache_ttl_seconds"] = "3600"
        entries["client_cache_ttl_sec"] = "3600"
        entries["show_filter_button"] = "true"
        entries["showFilterButton"] = "true"
        entries["allows_custom_filters"] = "true"
        entries["allowsCustomFilters"] = "true"
        entries["camera_filter_enabled"] = "true"
        entries["camera_filters_enabled"] = "true"
        entries["custom_filters_enabled"] = "true"
        entries["camera_filter_sheet_enabled"] = "true"
        entries["camera_filter_button_enabled"] = "true"
        entries["camera_filter_v2_enabled"] = "true"
        entries["all_filters_free"] = "true"
        entries["free_filters_enabled"] = "true"
        entries["ai_filters_enabled"] = "true"
        entries["camera_filter_unlocked"] = "true"
        entries["camera_filters_unlocked"] = "true"
        entries["camera_filter_requires_gold"] = "false"
        entries["camera_filters_requires_gold"] = "false"
        entries["filter_requires_gold"] = "false"
        entries["filters_require_gold"] = "false"
        entries["filtered_image_requires_gold"] = "false"
        entries["filter_selection_enabled"] = "true"
        entries["camera_filter_sheet_selection_enabled"] = "true"
        entries["sheet_filters_selectable"] = "true"
        entries["overlay_navigator_enabled"] = "true"
        entries["captions_enabled"] = "true"
        entries["legacy_captions_enabled"] = "true"
        if "camera_filter_config" in entries and entries["camera_filter_config"]:
            entries["camera_filters_config"] = entries["camera_filter_config"]

        user_config_frame = None
        frame_ver = "1"
        has_custom_frames = False
        has_custom_captions = False
        if uid:
            db = load_users_db()
            u_info = db.get("users", {}).get(uid, {})
            has_custom_frames = bool(u_info.get("custom_frames"))
            has_custom_captions = bool(u_info.get("custom_captions"))
            user_config_frame = u_info.get("frame")
            frame_ver = str(u_info.get("frame_updated_at", "1"))
            if not user_config_frame:
                cand_frame = f"user_{uid}.png"
                if os.path.exists(os.path.join(BASE_DIR, "assets", "frames", cand_frame)):
                    user_config_frame = cand_frame

        if user_config_frame or has_custom_frames or has_custom_captions:
            import copy
            user_data = copy.deepcopy(raw_data)
            u_entries = user_data.setdefault("entries", {})
            if has_custom_frames:
                try:
                    u_cfc = json.loads(u_entries.get("camera_filter_config", "{}"))
                    _inject_user_custom_frames_into_cfc(uid, u_cfc)
                    u_entries["camera_filter_config"] = json.dumps(u_cfc, ensure_ascii=False)
                    u_entries["camera_filters_config"] = u_entries["camera_filter_config"]
                except Exception as e_ucfc:
                    print(f"⚠️ [USER CUSTOM FRAMES INJECT ERR]: {e_ucfc}")
            if has_custom_captions:
                try:
                    _inject_user_custom_captions_into_entries(uid, u_entries)
                except Exception as e_ucc:
                    print(f"⚠️ [USER CUSTOM CAPTIONS INJECT ERR]: {e_ucc}")
            if user_config_frame:
                frame_uid = f"frame_{uid}_{frame_ver}"
                frame_url = f"https://firebaseremoteconfig.googleapis.com/assets/frames/{user_config_frame}"
                custom_frame_obj = json.dumps({
                    "uid": frame_uid,
                    "url": frame_url,
                    "placement": "above",
                    "width": 1080,
                    "height": 1080
                }, ensure_ascii=False)
                u_entries["synced_widget_frame"] = custom_frame_obj
                u_entries["widget_frame_event"] = custom_frame_obj
            return JSONResponse(user_data, status_code=200, headers={"Content-Type": "application/json", "Cache-Control": "private, no-store"})

        return JSONResponse(raw_data, status_code=200, headers={"Content-Type": "application/json", "Cache-Control": "public, max-age=3600"})

    real_fb = await forward_to_real_server(request, "https://firebaseremoteconfig.googleapis.com")
    if real_fb is not None:
        return real_fb
    return JSONResponse({}, status_code=200, headers={"Content-Type": "application/json", "Cache-Control": "no-store"})

# ==============================================================================
# LOCKET API REVERSE PROXY & FILTER DISPATCHER (STANDALONE INDEPENDENT SERVER)
# ==============================================================================
LOCKET_RELAY_HOSTS = {
    "us-central1-locket-4252a.cloudfunctions.net"
}
FILTER_ENDPOINT_NAMES = {
    "getfilters", "filters", "generatefilteredimage", "applyfilter",
    "tryfilter", "selectfilter", "filtermoment", "createfiltermoment",
    "createfilter"
}

_LOCKET_PROXY_SESSION = requests.Session()
_LOCKET_PROXY_SESSION.headers.update({
    "User-Agent": "Locket/1.140.0 (iPhone; iOS 17.5.1)"
})

def is_locket_filter_request(path: str) -> bool:
    clean = path.strip("/").lower()
    parts = clean.split("/")
    return any(p in FILTER_ENDPOINT_NAMES for p in parts)

async def _forward_cloudfunctions_relay(method: str, path: str, query: str, fwd_headers: dict, body: bytes) -> httpx.Response:
    """Async relay for Locket Cloud Functions calls (postMomentV2, feeds, auth) with retry and loop guard."""
    qs = f"?{query}" if query else ""
    targets = [f"https://api.locketcamera.com{path}{qs}"]

    try:
        resolved_cf = socket.gethostbyname("us-central1-locket-4252a.cloudfunctions.net")
        if resolved_cf not in ("127.0.0.1", "0.0.0.0", SERVER_DOMAIN_OR_IP, DOH_TARGET_IP):
            targets.append(f"https://us-central1-locket-4252a.cloudfunctions.net{path}{qs}")
    except Exception:
        pass

    last_err = None
    async with httpx.AsyncClient(timeout=45.0, follow_redirects=False) as cl:
        for t_idx, target_url in enumerate(targets):
            hdrs = dict(fwd_headers)
            hdrs["Host"] = "api.locketcamera.com" if t_idx == 0 else "us-central1-locket-4252a.cloudfunctions.net"
            for attempt in range(2):
                try:
                    resp = await cl.request(method, target_url, headers=hdrs, content=body)
                    if t_idx == 0 and resp.status_code == 404 and len(targets) > 1:
                        break
                    return resp
                except httpx.TransportError as ex:
                    last_err = ex
                    if attempt == 0:
                        await asyncio.sleep(0.25)
                        continue
    if last_err:
        raise last_err
    raise RuntimeError("No relay target succeeded")


@app.middleware("http")
async def locket_relay_proxy_middleware(request: Request, call_next):
    path = request.url.path
    clean_p = path.strip("/").lower()

    # 0. Nếu là yêu cầu ảnh filter, file tĩnh hoặc LocketCloud -> Trực tiếp cho FastAPI xử lý, KHÔNG proxy
    if any(k in clean_p for k in ["ai-filters", "ai-filter", "assets", "static", "locketcloud", "v0/b", "user-frames"]):
        return await call_next(request)

    host = (request.url.hostname or "").lower()
    if host not in LOCKET_RELAY_HOSTS:
        return await call_next(request)

    method = request.method.upper()

    # 1. Nếu là lệnh gọi xử lý filter / photobooth -> Chuyển về engine nội bộ
    if is_locket_filter_request(path):
        if clean_p.endswith("getfilters") or clean_p == "filters" or clean_p.endswith("/filters"):
            return await route_get_filters(request)
        return await handle_generate_filtered_image(request)

    # 2. Nếu là các lệnh gọi thông thường khác của Locket (postMomentV2, bạn bè, bảng tin) -> Proxy bất đồng bộ (hỗ trợ 4G upload ổn định)
    body = await request.body()
    fwd_headers = {}
    skip_req_hdrs = {"host", "content-length", "connection", "transfer-encoding", "accept-encoding"}
    for k, v in request.headers.items():
        if k.lower() not in skip_req_hdrs:
            fwd_headers[k] = v
    if not any(k.lower() == "user-agent" for k in fwd_headers):
        fwd_headers["User-Agent"] = "Locket/1.140.0 (iPhone; iOS 17.5.1)"

    try:
        resp = await _forward_cloudfunctions_relay(method, path, request.url.query or "", fwd_headers, body)
        resp_headers = {}
        skip_resp_hdrs = {"content-encoding", "content-length", "transfer-encoding", "connection", "alt-svc", "alt-used"}
        for k, v in resp.headers.items():
            if k.lower() not in skip_resp_hdrs:
                resp_headers[k] = v
        resp_headers["Access-Control-Allow-Origin"] = "*"
        resp_headers["Alt-Svc"] = "clear"
        return Response(content=resp.content, status_code=resp.status_code, headers=resp_headers)
    except Exception as e:
        print(f"⚠️ [LOCKET RELAY ERROR] {method} {path}: {e}")
        return JSONResponse({"error": {"status": "UNAVAILABLE", "message": f"Upstream relay error: {e}"}}, status_code=502)


def _is_doh_client_allowed(client_ip: str, dns_token: str = "") -> tuple[bool, str]:
    """Kiểm tra quyền dùng DoH theo token + hạn gói (không khóa cứng IP khi đổi Wi-Fi / 4G)."""
    with _USERS_DB_LOCK:
        db = load_users_db()
        users = db.get("users", {})
        mode = db.get("config", {}).get("mode", "whitelist_only")
        now_utc = datetime.datetime.now(datetime.timezone.utc)

        if dns_token:
            for uid, u in users.items():
                if u.get("dns_token") == dns_token:
                    exp_dt = parse_datetime_safe(u.get("expires_at", ""))
                    if exp_dt and now_utc > exp_dt:
                        if u.get("status") == "active":
                            _cancel_expired_user_record(uid, u, now_utc)
                            save_users_db(db)
                        return False, f"Tài khoản '{uid}' đã hết hạn"
                    if u.get("status") != "active":
                        return False, f"Tài khoản '{uid}' đang bị khóa/hết hạn ({u.get('status')})"
                    if u.get("strict_ip_lock", False) and client_ip:
                        bound_ip = (u.get("bound_ip") or "").strip()
                        if bound_ip and bound_ip != client_ip:
                            return False, f"IP lạ {client_ip} != IP đã khóa {bound_ip}"
                    if client_ip:
                        CLIENT_IP_TO_UID[client_ip] = uid
                        if u.get("last_ip") != client_ip:
                            u["last_ip"] = client_ip
                            save_users_db(db)
                    return True, uid
            return False, f"Token DNS '{dns_token}' không hợp lệ"

    # Với endpoint /dns-query dùng chung: luôn định tuyến MOCK_DOMAINS về HTTPS server
    # để tầng HTTPS xác thực chính xác theo từng Locket UID (tránh rò về server thật khi đổi IP Wi-Fi/4G).
    mapped_uid = CLIENT_IP_TO_UID.get(client_ip) if client_ip else ""
    return True, (mapped_uid or mode)

@app.get("/dns-query")
@app.post("/dns-query")
@app.get("/dns-query/{dns_token}")
@app.post("/dns-query/{dns_token}")
async def handle_doh(request: Request, dns_token: str = ""):
    if request.method == "POST":
        body = await request.body()
    else:
        dns_param = request.query_params.get("dns", "")
        if not dns_param:
            raise HTTPException(status_code=400, detail="Thiếu dns query parameter")
        padding = "=" * ((4 - len(dns_param) % 4) % 4)
        body = base64.urlsafe_b64decode(dns_param + padding)

    try:
        req_msg = dns.message.from_wire(body)
        resp_msg = dns.message.make_response(req_msg)
        resp_msg.flags |= dns.flags.RA
        target_ipv4 = DOH_TARGET_IP
        target_ipv6 = DOH_TARGET_IPV6

        client_ip = _get_client_ip(request)
        doh_allowed, doh_reason = _is_doh_client_allowed(client_ip, dns_token)

        for q in req_msg.question:
            q_name = q.name.to_text().rstrip(".").lower()
            should_spoof = any(d in q_name for d in MOCK_DOMAINS)

            if should_spoof:
                if not doh_allowed:
                    print(f"🚫 [DoH BLOCKED] '{q_name}' từ IP {client_ip} ({doh_reason}) -> Trả DNS thật 1.1.1.1!")
                    break
                print(f"🔀 [DoH SPOOF] '{q_name}' (type {q.rdtype}) -> Trỏ về {target_ipv4} (IP: {client_ip}, User: {doh_reason})")
                if q.rdtype in (dns.rdatatype.A, dns.rdatatype.ANY):
                    rdata = dns.rrset.from_text(q.name, 60, dns.rdataclass.IN, dns.rdatatype.A, target_ipv4)
                    resp_msg.answer.append(rdata)
                elif q.rdtype == dns.rdatatype.AAAA and target_ipv6:
                    try:
                        ipaddress.IPv6Address(target_ipv6)
                        rdata6 = dns.rrset.from_text(q.name, 60, dns.rdataclass.IN, dns.rdatatype.AAAA, target_ipv6)
                        resp_msg.answer.append(rdata6)
                    except Exception:
                        pass
                else:
                    # RFC 2308 negative-cache NODATA for AAAA (when no IPv6) and HTTPS/SVCB (type 64/65) so iOS 4G keeps TCP HTTPS without stalling on QUIC
                    try:
                        soa = dns.rrset.from_text(
                            q.name, 60, dns.rdataclass.IN, dns.rdatatype.SOA,
                            "ns1.locketgold.internal. hostmaster.locketgold.internal. 1 3600 600 86400 60"
                        )
                        resp_msg.authority.append(soa)
                    except Exception:
                        pass
                return BaseResponse(content=resp_msg.to_wire(), media_type="application/dns-message")

        loop = asyncio.get_running_loop()
        for upstream_dns in ("1.1.1.1", "8.8.8.8"):
            try:
                upstream_resp = await loop.run_in_executor(None, lambda ip=upstream_dns: dns.query.udp(req_msg, ip, timeout=1.5))
                return BaseResponse(content=upstream_resp.to_wire(), media_type="application/dns-message")
            except Exception:
                continue
        return BaseResponse(content=resp_msg.to_wire(), media_type="application/dns-message")
    except Exception as e:
        print("Lỗi DoH:", e)
        raise HTTPException(status_code=400, detail=str(e))

# 12. GIAO DIỆN WEB ADMIN QUẢN TRỊ TOÀN DIỆN (UP GOLD + NGUỒN GOLD + NODNS)
@app.get("/photobooth", response_class=HTMLResponse)
async def photobooth_studio_page():
    try:
        import photobooth_manager
        return HTMLResponse(photobooth_manager.render_photobooth_page())
    except Exception as e:
        return HTMLResponse(f"<h1>Lỗi tải Photobooth Studio: {e}</h1>")

@app.get("/api/photobooth/catalog")
async def api_photobooth_catalog():
    try:
        import photobooth_manager
        return JSONResponse(photobooth_manager.get_photobooth_catalog())
    except Exception as e:
        return JSONResponse({"error": str(e), "categories": [], "frames": []})

@app.post("/api/photobooth/upload")
async def api_photobooth_upload(request: Request):
    """API tải lên khung ảnh (Khung đơn / Photobooth 4 ô)."""
    try:
        from fastapi import UploadFile, Form
        form = await request.form()
        file = form.get("file")
        frame_id = (form.get("frame_id") or form.get("id") or "").strip()
        name = (form.get("name") or frame_id).strip()
        category = (form.get("category") or "Photobooth 📸").strip()
        frame_type = (form.get("frame_type") or "photobooth").strip()

        if not file:
            return JSONResponse({"success": False, "message": "Vui lòng chọn file ảnh PNG!"}, status_code=400)
        
        file_bytes = await file.read()
        if not file_bytes:
            return JSONResponse({"success": False, "message": "File ảnh rỗng!"}, status_code=400)

        import photobooth_manager
        res = photobooth_manager.add_photobooth_frame(
            frame_id=frame_id or f"frame_{int(time.time())}",
            name=name,
            category_name=category,
            image_bytes=file_bytes,
            frame_type=frame_type,
            auto_sync_vps=False
        )
        # Nạp lại mapping filter
        init_filter_asset_mapping()
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)

@app.post("/api/photobooth/create-ai")
async def api_photobooth_create_ai(request: Request):
    """API thêm hiệu ứng AI / Filter AI với prompt tùy chỉnh."""
    try:
        body = await request.json()
        filter_id = (body.get("filter_id") or body.get("id") or "").strip()
        name = (body.get("name") or filter_id).strip()
        prompt = (body.get("prompt") or "").strip()
        icon_url = (body.get("icon_url") or "https://filter.mhieu271106.workers.dev/assets/ai/stk_tai_tho.png").strip()

        if not filter_id or not prompt:
            return JSONResponse({"success": False, "message": "Thiếu filter_id hoặc prompt mô tả!"}, status_code=400)

        clean_id = re.sub(r'[^a-zA-Z0-9_]', '_', filter_id.lower()).strip('_')
        if not clean_id.startswith("stk_") and not clean_id.startswith("ai_"):
            clean_id = f"stk_{clean_id}"

        # 1. Thêm vào AI_FILTER_IDS
        AI_FILTER_IDS.add(clean_id)

        # 2. Thêm prompt vào gemini_filter
        if "gemini_filter" in globals() and gemini_filter:
            prompts_dict = getattr(gemini_filter, "LOCKET_FILTER_PROMPTS", None)
            if isinstance(prompts_dict, dict):
                prompts_dict[clean_id] = prompt

        # 3. Cập nhật vào remote_config.json
        category_name = "Hiệu Ứng AI 3D Hot 🔥"
        for config_path in [REMOTE_CONFIG_FILE, os.path.join(BASE_DIR, "local_remote_config.json")]:
            if not os.path.exists(config_path):
                continue
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    rc = json.load(f)
                rc.pop("error", None)
                cfc = json.loads(rc.get("entries", {}).get("camera_filter_config", "{}"))

                # Sheet filters
                for sheet_key in ("sheet_filters", "sheetFilters"):
                    sheet = cfc.setdefault(sheet_key, [])
                    target_cat = None
                    for cat in sheet:
                        t = cat.get("title", {})
                        if t.get("vi") == category_name or t.get("en") == category_name:
                            target_cat = cat
                            break
                    if target_cat:
                        fids = target_cat.setdefault("filter_ids", [])
                        if clean_id not in fids:
                            fids.insert(0, clean_id)
                    else:
                        sheet.insert(0, {
                            "title": {"en": category_name, "vi": category_name},
                            "filter_ids": [clean_id]
                        })

                # Picker
                for picker_key in ("picker_filters", "pickerFilters"):
                    picker = cfc.setdefault(picker_key, [])
                    if clean_id in picker:
                        picker.remove(clean_id)
                    picker.insert(0, clean_id)

                ai_filter_meta = {
                    "uid": clean_id,
                    "id": clean_id,
                    "name": name,
                    "category": category_name,
                    "prompt": prompt,
                    "style": "cutout",
                    "type": "normal",
                    "filterType": "normal",
                    "overlay": True,
                    "imageUrl": icon_url,
                    "iconUrl": icon_url,
                    "overlayImageUrl": icon_url,
                    "overlayImageURL": icon_url,
                    "tintColor": "#A855F7",
                    "colors": ["#A855F7", "#EC4899"],
                    "captureButtonColors": ["#A855F7", "#EC4899"],
                    "icon": {
                        "url": icon_url,
                        "iconUrl": icon_url,
                        "remoteImage": icon_url,
                        "sfSymbol": "sparkles",
                        "symbol": "sparkles",
                        "emoji": "✨"
                    },
                    "outputUrl": None,
                    "productUrl": None,
                    "textColor": "#FFFFFF",
                    "referenceImages": [],
                    "requires_gold": False,
                    "requiresGold": False,
                    "is_gold": False,
                    "isGold": False,
                    "unlocked": True,
                    "is_unlocked": True,
                    "isUnlocked": True,
                    "free": True,
                    "allowsTryFilter": True,
                    "allows_try_filter": True,
                    "tryButtonEnabled": True,
                    "try_button_enabled": True
                }

                for flist_key in ("remote_filters", "remoteFilters", "filters"):
                    flist = cfc.setdefault(flist_key, [])
                    flist = [f for f in flist if (f.get("id") if isinstance(f, dict) else f) != clean_id and (f.get("uid") if isinstance(f, dict) else f) != clean_id]
                    flist.insert(0, ai_filter_meta)
                    cfc[flist_key] = flist

                rc["entries"]["camera_filter_config"] = json.dumps(cfc, ensure_ascii=False)
                rc["entries"]["camera_filters_config"] = rc["entries"]["camera_filter_config"]
                rc["templateVersion"] = str(int(time.time() * 1000))
                rc["state"] = "UPDATE"
                with open(config_path, "w", encoding="utf-8") as f:
                    json.dump(rc, f, ensure_ascii=False, indent=2)
            except Exception as e_rc:
                print(f"⚠️ [AI FILTER SAVE CONFIG ERR]: {e_rc}")

        init_filter_asset_mapping()
        return JSONResponse({"success": True, "filter_id": clean_id, "name": name, "prompt": prompt})
    except Exception as e:
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)

@app.post("/api/photobooth/delete")
async def api_photobooth_delete(request: Request):
    """API xóa khung khỏi hệ thống."""
    try:
        body = await request.json()
        frame_id = (body.get("frame_id") or body.get("id") or "").strip()
        if not frame_id:
            return JSONResponse({"success": False, "message": "Thiếu frame_id!"}, status_code=400)

        import photobooth_manager
        res = photobooth_manager.delete_photobooth_frame(frame_id, auto_sync_vps=False)
        init_filter_asset_mapping()
        return JSONResponse({"success": True, "result": res})
    except Exception as e:
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)

@app.get("/admin", response_class=HTMLResponse)
async def admin_page():
    return """
    <!DOCTYPE html>
    <html lang="vi">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>Locket Gold Admin Studio - Quản Trị Hệ Thống</title>
      <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
      <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
      <style>
        :root {
          --bg-main: #06090e;
          --panel: rgba(15, 23, 42, 0.75);
          --panel-card: rgba(30, 41, 59, 0.55);
          --border: rgba(255, 215, 0, 0.2);
          --border-subtle: rgba(255, 255, 255, 0.08);
          --gold: #f59e0b;
          --gold-light: #fde68a;
          --gold-gradient: linear-gradient(135deg, #ffd700 0%, #f59e0b 50%, #d97706 100%);
          --gold-btn: linear-gradient(135deg, #ffe066 0%, #f59e0b 100%);
          --green: #10b981;
          --green-bg: rgba(16, 185, 129, 0.15);
          --red: #ef4444;
          --red-bg: rgba(239, 68, 68, 0.15);
          --blue: #3b82f6;
          --blue-bg: rgba(59, 130, 246, 0.15);
          --purple: #a855f7;
          --purple-bg: rgba(168, 85, 247, 0.15);
          --text: #f8fafc;
          --text-muted: #94a3b8;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Outfit', sans-serif; }
        body { background: var(--bg-main); color: var(--text); min-height: 100vh; padding: 20px 16px 80px; display: flex; flex-direction: column; align-items: center; }
        .container { width: 100%; max-width: 1200px; }

        /* HEADER */
        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; padding: 18px 24px; background: var(--panel); border: 1px solid var(--border); border-radius: 20px; backdrop-filter: blur(20px); flex-wrap: wrap; gap: 14px; }
        .brand { display: flex; align-items: center; gap: 14px; }
        .brand-icon { width: 46px; height: 46px; background: var(--gold-btn); border-radius: 14px; display: flex; align-items: center; justify-content: center; color: #000; font-size: 22px; box-shadow: 0 0 20px rgba(245, 158, 11, 0.4); }
        .brand h1 { font-size: 20px; font-weight: 800; color: #ffd700; letter-spacing: -0.3px; }
        .brand p { font-size: 12px; color: var(--text-muted); }
        .header-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .mode-badge { font-size: 12px; padding: 6px 14px; border-radius: 10px; font-weight: 600; cursor: pointer; transition: 0.2s; display: inline-flex; align-items: center; gap: 6px; }
        .mode-all { background: var(--green-bg); border: 1px solid rgba(16, 185, 129, 0.4); color: #34d399; }
        .mode-white { background: var(--blue-bg); border: 1px solid rgba(59, 130, 246, 0.4); color: #60a5fa; }

        /* STATS CARDS */
        .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 24px; }
        .stat-card { background: var(--panel); border: 1px solid var(--border-subtle); border-radius: 16px; padding: 16px 20px; backdrop-filter: blur(15px); display: flex; align-items: center; gap: 16px; transition: transform 0.2s, border-color 0.2s; }
        .stat-card:hover { transform: translateY(-2px); border-color: var(--border); }
        .stat-icon { width: 44px; height: 44px; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-size: 20px; flex-shrink: 0; }
        .stat-num { font-size: 22px; font-weight: 800; color: #fff; line-height: 1.2; }
        .stat-lbl { font-size: 12px; color: var(--text-muted); }

        /* TABS */
        .tabs { display: flex; gap: 8px; margin-bottom: 22px; background: rgba(0,0,0,0.4); padding: 6px; border-radius: 14px; border: 1px solid rgba(255,255,255,0.06); overflow-x: auto; }
        .tab-btn { flex: 1; min-width: 150px; padding: 12px 16px; border: none; background: transparent; color: var(--text-muted); font-size: 13px; font-weight: 700; border-radius: 10px; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 8px; transition: 0.2s; white-space: nowrap; }
        .tab-btn:hover { color: #fff; background: rgba(255,255,255,0.04); }
        .tab-btn.active { background: var(--gold-btn); color: #000; box-shadow: 0 4px 15px rgba(245, 158, 11, 0.35); }
        .tab-pane { display: none; }
        .tab-pane.active { display: block; animation: fadeIn 0.25s ease-out; }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }

        /* CARDS */
        .card { background: var(--panel); border: 1px solid var(--border-subtle); border-radius: 20px; padding: 24px; margin-bottom: 20px; backdrop-filter: blur(20px); }
        .card-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; flex-wrap: wrap; gap: 12px; }
        .card-title { font-size: 17px; font-weight: 700; color: #ffd700; display: flex; align-items: center; gap: 10px; }

        /* FORM CONTROLS */
        .form-row { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
        input, select, textarea { background: rgba(0,0,0,0.55); border: 1px solid rgba(255,255,255,0.12); color: #fff; padding: 12px 16px; border-radius: 12px; font-size: 14px; outline: none; transition: 0.2s; flex: 1; min-width: 200px; }
        input:focus, select:focus, textarea:focus { border-color: var(--gold); box-shadow: 0 0 10px rgba(245, 158, 11, 0.2); }
        select option { background: #0f172a; color: #fff; }

        .btn { background: var(--gold-btn); color: #000; border: none; font-weight: 700; padding: 12px 22px; border-radius: 12px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 8px; font-size: 14px; transition: 0.2s; white-space: nowrap; text-decoration: none; }
        .btn:hover { transform: translateY(-2px); box-shadow: 0 6px 20px rgba(245, 158, 11, 0.4); }
        .btn-secondary { background: rgba(255,255,255,0.08); color: #fff; border: 1px solid rgba(255,255,255,0.15); }
        .btn-secondary:hover { background: rgba(255,255,255,0.15); }
        .btn-danger { background: var(--red-bg); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); }
        .btn-danger:hover { background: #ef4444; color: #fff; }
        .btn-success { background: var(--green-bg); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4); }
        .btn-success:hover { background: #10b981; color: #fff; }
        .btn-sm { padding: 6px 12px; font-size: 12px; border-radius: 8px; }

        /* SEARCH & FILTER BAR */
        .filter-bar { display: flex; gap: 12px; margin-bottom: 18px; flex-wrap: wrap; align-items: center; }
        .search-input-wrap { position: relative; flex: 1; min-width: 250px; }
        .search-input-wrap i { position: absolute; left: 14px; top: 50%; transform: translateY(-50%); color: var(--text-muted); }
        .search-input-wrap input { padding-left: 40px; width: 100%; }

        /* TABLE */
        .table-responsive { width: 100%; overflow-x: auto; border-radius: 16px; border: 1px solid rgba(255,255,255,0.06); }
        table { width: 100%; border-collapse: collapse; text-align: left; font-size: 13.5px; }
        thead tr { background: rgba(0,0,0,0.5); }
        th { padding: 14px 16px; color: var(--text-muted); font-weight: 700; font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.5px; white-space: nowrap; }
        td { padding: 14px 16px; border-top: 1px solid rgba(255,255,255,0.05); vertical-align: middle; }
        tbody tr:hover td { background: rgba(255,255,255,0.025); }

        /* USER ROW COMPONENTS */
        .user-cell { display: flex; align-items: center; gap: 12px; }
        .avatar-img { width: 44px; height: 44px; border-radius: 50%; object-fit: cover; border: 2px solid var(--gold); background: #1e293b; flex-shrink: 0; }
        .user-name-title { font-weight: 700; color: #fff; font-size: 14px; display: flex; align-items: center; gap: 6px; }
        .user-sub { font-size: 12px; color: var(--text-muted); margin-top: 2px; }
        .uid-code { font-family: 'JetBrains Mono', monospace; font-size: 11px; background: rgba(0,0,0,0.5); padding: 3px 8px; border-radius: 6px; color: #ffd700; border: 1px solid rgba(255,215,0,0.2); display: inline-flex; align-items: center; gap: 6px; }
        .btn-copy { cursor: pointer; color: var(--text-muted); transition: 0.2s; }
        .btn-copy:hover { color: #fff; }

        /* BADGES */
        .badge { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 8px; font-size: 11.5px; font-weight: 700; white-space: nowrap; }
        .badge-active { background: var(--green-bg); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4); }
        .badge-blocked { background: var(--red-bg); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); }
        .badge-expired { background: rgba(245, 158, 11, 0.15); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); }
        .badge-admin { background: rgba(245, 158, 11, 0.15); color: #ffd700; border: 1px solid rgba(255, 215, 0, 0.4); }
        .badge-ctv { background: var(--blue-bg); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.4); }
        .badge-pkg { background: rgba(255,255,255,0.06); color: #e2e8f0; border: 1px solid rgba(255,255,255,0.12); }
        .badge-frame { background: var(--purple-bg); color: #c084fc; border: 1px solid rgba(168, 85, 247, 0.4); font-size: 10.5px; padding: 2px 6px; border-radius: 6px; }

        /* RESULT BOX */
        .result-box { margin-top: 16px; padding: 18px; border-radius: 14px; display: none; }
        .result-success { background: var(--green-bg); border: 1px solid rgba(16, 185, 129, 0.4); color: #34d399; }
        .result-error { background: var(--red-bg); border: 1px solid rgba(239, 68, 68, 0.4); color: #f87171; }

        /* MODAL */
        .modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.75); backdrop-filter: blur(8px); display: none; align-items: center; justify-content: center; z-index: 9999; padding: 20px; }
        .modal-card { background: #0f172a; border: 1px solid var(--border); border-radius: 22px; width: 100%; max-width: 520px; padding: 28px; box-shadow: 0 25px 60px rgba(0,0,0,0.6); position: relative; }
        .modal-close { position: absolute; top: 20px; right: 20px; background: none; border: none; color: var(--text-muted); font-size: 20px; cursor: pointer; transition: 0.2s; }
        .modal-close:hover { color: #fff; }

        /* TOAST */
        #toast-container { position: fixed; bottom: 24px; right: 24px; z-index: 10000; display: flex; flex-direction: column; gap: 10px; }
        .toast { background: rgba(15, 23, 42, 0.95); border: 1px solid var(--border); padding: 14px 20px; border-radius: 12px; color: #fff; font-size: 13.5px; font-weight: 600; display: flex; align-items: center; gap: 10px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); backdrop-filter: blur(10px); animation: slideIn 0.25s ease-out; }
        @keyframes slideIn { from { opacity: 0; transform: translateX(20px); } to { opacity: 1; transform: translateX(0); } }

        /* LOGIN OVERLAY */
        #login-overlay {
          position: fixed;
          inset: 0;
          background: radial-gradient(circle at 50% 30%, rgba(245, 158, 11, 0.15) 0%, rgba(6, 9, 14, 0.96) 75%);
          backdrop-filter: blur(25px);
          display: flex;
          align-items: center;
          justify-content: center;
          z-index: 99999;
          padding: 20px;
        }
        .login-card {
          background: rgba(15, 23, 42, 0.85);
          border: 1px solid rgba(255, 215, 0, 0.35);
          border-radius: 28px;
          width: 100%;
          max-width: 440px;
          padding: 40px 32px;
          box-shadow: 0 25px 60px rgba(0, 0, 0, 0.7), 0 0 40px rgba(245, 158, 11, 0.18);
          text-align: center;
          animation: modalPop 0.3s cubic-bezier(0.16, 1, 0.3, 1);
          position: relative;
        }
        @keyframes modalPop {
          from { opacity: 0; transform: scale(0.92) translateY(12px); }
          to { opacity: 1; transform: scale(1) translateY(0); }
        }
        .login-icon {
          width: 72px;
          height: 72px;
          background: var(--gold-btn);
          border-radius: 24px;
          display: flex;
          align-items: center;
          justify-content: center;
          color: #000;
          font-size: 34px;
          margin: 0 auto 20px;
          box-shadow: 0 0 30px rgba(245, 158, 11, 0.5);
          animation: pulseGold 3s infinite alternate ease-in-out;
        }
        @keyframes pulseGold {
          0% { transform: scale(1); box-shadow: 0 0 25px rgba(245, 158, 11, 0.4); }
          100% { transform: scale(1.04); box-shadow: 0 0 40px rgba(245, 158, 11, 0.7); }
        }
        .login-title {
          font-size: 24px;
          font-weight: 800;
          color: #ffd700;
          letter-spacing: -0.5px;
          margin-bottom: 6px;
        }
        .login-sub {
          font-size: 13px;
          color: var(--text-muted);
          line-height: 1.5;
          margin-bottom: 26px;
        }
        .pwd-input-wrap {
          position: relative;
          margin-bottom: 18px;
        }
        .pwd-input-wrap i.prefix-icon {
          position: absolute;
          left: 16px;
          top: 50%;
          transform: translateY(-50%);
          color: #f59e0b;
          font-size: 16px;
        }
        .pwd-input-wrap input {
          width: 100%;
          padding: 14px 46px 14px 44px;
          font-size: 15px;
          background: rgba(0, 0, 0, 0.65);
          border: 1px solid rgba(255, 215, 0, 0.3);
          border-radius: 14px;
          color: #fff;
          letter-spacing: 0.5px;
        }
        .pwd-input-wrap input:focus {
          border-color: #ffd700;
          box-shadow: 0 0 15px rgba(245, 158, 11, 0.35);
        }
        .pwd-toggle-btn {
          position: absolute;
          right: 14px;
          top: 50%;
          transform: translateY(-50%);
          background: none;
          border: none;
          color: var(--text-muted);
          font-size: 15px;
          cursor: pointer;
          transition: color 0.2s;
        }
        .pwd-toggle-btn:hover { color: #ffd700; }
        .login-error {
          background: var(--red-bg);
          border: 1px solid rgba(239, 68, 68, 0.4);
          color: #f87171;
          font-size: 13px;
          padding: 10px 14px;
          border-radius: 10px;
          margin-bottom: 18px;
          display: none;
        }
        .shake {
          animation: shakeAnim 0.4s ease-in-out;
        }
        @keyframes shakeAnim {
          0%, 100% { transform: translateX(0); }
          20%, 60% { transform: translateX(-8px); }
          40%, 80% { transform: translateX(8px); }
        }
      </style>
    </head>
    <body>
      <!-- MÀN HÌNH ĐĂNG NHẬP ADMIN BẢO MẬT (LOCAL IP / VPS) -->
      <div id="login-overlay">
        <div class="login-card" id="login-card-box">
          <div class="login-icon"><i class="fa-solid fa-crown"></i></div>
          <h2 class="login-title">Locket Gold Studio</h2>
          <p class="login-sub">Khu vực quản trị hệ thống Local / VPS.<br>Vui lòng nhập mật khẩu xác thực để tiếp tục.</p>

          <form onsubmit="doLogin(event)">
            <div class="pwd-input-wrap">
              <i class="fa-solid fa-lock prefix-icon"></i>
              <input type="password" id="admin-password-input" placeholder="Nhập mật khẩu Admin..." autocomplete="current-password" required>
              <button type="button" class="pwd-toggle-btn" onclick="togglePasswordVisibility()" title="Ẩn/Hiện mật khẩu">
                <i class="fa-solid fa-eye" id="pwd-eye-icon"></i>
              </button>
            </div>

            <div id="login-error-msg" class="login-error"></div>

            <button type="submit" id="btn-login-submit" class="btn" style="width: 100%; padding: 14px; font-size: 15px; border-radius: 14px;">
              <i class="fa-solid fa-key"></i> Đăng Nhập Quản Trị
            </button>
          </form>

          <div style="margin-top: 20px; font-size: 11.5px; color: var(--text-muted);">
            <i class="fa-solid fa-shield-halved" style="color: #34d399;"></i> Bảo vệ mật khẩu VPS &bull; Phiên làm việc an toàn
          </div>
        </div>
      </div>

      <!-- BẢNG ĐIỀU KHIỂN QUẢN TRỊ ADMIN -->
      <div class="container" id="admin-dashboard" style="display: none;">
        <!-- HEADER -->
        <div class="header">
          <div class="brand">
            <div class="brand-icon"><i class="fa-solid fa-crown"></i></div>
            <div>
              <h1>Locket Gold Admin Studio</h1>
              <p>Hệ thống Quản trị Người Dùng Locket Gold & NoDNS</p>
            </div>
          </div>
          <div class="header-actions">
            <div id="mode-badge" class="mode-badge mode-all" onclick="toggleDnsMode()" title="Bấm để đổi chế độ">
              <i class="fa-solid fa-shield-halved"></i>
              <span id="dns-mode-text">Chế độ: Cho phép tất cả (Blacklist)</span>
            </div>
            <a href="/photobooth" class="btn btn-sm" style="background: var(--gold-btn); color: #000; text-decoration: none;" target="_blank">
              <i class="fa-solid fa-camera-retro"></i> Photobooth Studio
            </a>
            <a href="/api/admin/export-users" class="btn btn-secondary btn-sm" download>
              <i class="fa-solid fa-download"></i> Sao Lưu JSON
            </a>
            <button class="btn btn-danger btn-sm" onclick="doLogout()" title="Đăng xuất khỏi trang quản trị">
              <i class="fa-solid fa-arrow-right-from-bracket"></i> Đăng Xuất
            </button>
          </div>
        </div>

        <!-- STATS CARDS -->
        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-icon" style="background: rgba(245, 158, 11, 0.15); color: #ffd700;">
              <i class="fa-solid fa-users"></i>
            </div>
            <div>
              <div class="stat-num" id="stat-total">0</div>
              <div class="stat-lbl">Tổng Người Đã Up Gold</div>
            </div>
          </div>

          <div class="stat-card">
            <div class="stat-icon" style="background: var(--green-bg); color: #34d399;">
              <i class="fa-solid fa-circle-check"></i>
            </div>
            <div>
              <div class="stat-num" id="stat-active" style="color:#34d399;">0</div>
              <div class="stat-lbl">Đang Có Gold (Active)</div>
            </div>
          </div>

          <div class="stat-card">
            <div class="stat-icon" style="background: var(--blue-bg); color: #60a5fa;">
              <i class="fa-solid fa-user-tie"></i>
            </div>
            <div>
              <div class="stat-num" id="stat-ctv" style="color:#60a5fa;">0</div>
              <div class="stat-lbl">Do CTV Kích Hoạt</div>
            </div>
          </div>

          <div class="stat-card">
            <div class="stat-icon" style="background: rgba(245, 158, 11, 0.2); color: #f59e0b;">
              <i class="fa-solid fa-crown"></i>
            </div>
            <div>
              <div class="stat-num" id="stat-admin" style="color:#f59e0b;">0</div>
              <div class="stat-lbl">Do Admin Kích Hoạt</div>
            </div>
          </div>

          <div class="stat-card">
            <div class="stat-icon" style="background: var(--red-bg); color: #f87171;">
              <i class="fa-solid fa-triangle-exclamation"></i>
            </div>
            <div>
              <div class="stat-num" id="stat-expired" style="color:#f87171;">0</div>
              <div class="stat-lbl">Hết Hạn / Bị Khóa</div>
            </div>
          </div>
        </div>

        <!-- TABS -->
        <div class="tabs">
          <button class="tab-btn active" onclick="switchTab('tab-users')">
            <i class="fa-solid fa-users-viewfinder"></i> Quản Lý Khách Hàng (<span id="tab-users-count">0</span>)
          </button>
          <button class="tab-btn" onclick="switchTab('tab-upgrade')">
            <i class="fa-solid fa-bolt"></i> Nâng Cấp Gold Mới
          </button>
          <button class="tab-btn" onclick="switchTab('tab-ai-credits')">
            <i class="fa-solid fa-wand-magic-sparkles"></i> Cộng Lượt Filter AI
          </button>
          <button class="tab-btn" onclick="switchTab('tab-ctvs')">
            <i class="fa-solid fa-user-group"></i> Cộng Tác Viên (<span id="tab-ctv-count">0</span>)
          </button>
          <button class="tab-btn" onclick="switchTab('tab-check')">
            <i class="fa-solid fa-magnifying-glass"></i> Tra Cứu Locket
          </button>
          <button class="tab-btn" onclick="switchTab('tab-settings')">
            <i class="fa-solid fa-gears"></i> Hệ Thống & Sao Lưu
          </button>
        </div>

        <!-- TAB 1: DANH SÁCH NGƯỜI DÙNG ĐÃ UP GOLD -->
        <div id="tab-users" class="tab-pane active">
          <div class="card">
            <div class="card-header">
              <div class="card-title">
                <i class="fa-solid fa-address-book"></i> Danh Sách Khách Hàng Đã Được Nâng Gold (Admin & CTV)
              </div>
              <button class="btn btn-secondary btn-sm" onclick="fetchUsers()">
                <i class="fa-solid fa-rotate"></i> Làm Mới Dữ Liệu
              </button>
            </div>

            <!-- SEARCH & FILTER -->
            <div class="filter-bar">
              <div class="search-input-wrap">
                <i class="fa-solid fa-search"></i>
                <input type="text" id="user-search" placeholder="Tìm theo username, tên, UID, CTV phụ trách, ghi chú..." oninput="applyFilters()">
              </div>
<!-- Đã tách độc lập Shadowrocket, máy chủ chỉ phục vụ khách DNS -->
              <select id="filter-status" onchange="applyFilters()" style="max-width: 180px;">
                <option value="all">Tất cả trạng thái</option>
                <option value="active">🟢 Đang có Gold</option>
                <option value="blocked">🔴 Đã khóa</option>
                <option value="expired">⏳ Đã hết hạn</option>
              </select>
              <select id="filter-creator" onchange="applyFilters()" style="max-width: 190px;">
                <option value="all">Tất cả người nâng</option>
                <option value="admin">👑 Do Admin nâng</option>
                <option value="ctv">👤 Do CTV nâng</option>
              </select>
            </div>

            <!-- TABLE -->
            <div class="table-responsive">
              <table>
                <thead>
                  <tr>
                    <th>Khách Hàng (Locket)</th>
                    <th>UID Locket</th>
                    <th>Người Nâng / Phụ Trách</th>
                    <th>Gói Dịch Vụ</th>
                    <th>Hạn Sử Dụng</th>
                    <th>Trạng Thái</th>
                    <th>Ghi Chú</th>
                    <th style="text-align: right;">Hành Động</th>
                  </tr>
                </thead>
                <tbody id="users-tbody">
                  <tr>
                    <td colspan="8" style="text-align:center; padding:40px; color:var(--text-muted);">
                      <i class="fa-solid fa-spinner fa-spin"></i> Đang tải danh sách người dùng...
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

          </div>
        </div>

        <!-- TAB 2: NÂNG CẤP GOLD TRỰC TIẾP -->
        <div id="tab-upgrade" class="tab-pane">
          <div class="card" style="max-width: 760px; margin: 0 auto 20px;">
            <div class="card-title"><i class="fa-solid fa-wand-magic-sparkles"></i> Nâng Cấp Locket Gold Trực Tiếp (Admin Engine)</div>
            <p style="font-size: 13.5px; color: var(--text-muted); margin-bottom: 20px; line-height: 1.6;">
              Nhập link kết bạn Locket hoặc username hoặc UID. Hệ thống sẽ tự động phân giải tài khoản, cấp quyền Gold và lưu đầy đủ thông tin vào cơ sở dữ liệu để kích hoạt ngay lập tức qua NoDNS / DoH / Cloudflare.
            </p>

            <div class="form-row">
              <input type="text" id="up-target" placeholder="Nhập Link locket.cam/... hoặc @username hoặc UID 28 ký tự...">
            </div>

            <div class="form-row">
              <select id="up-package" onchange="toggleCustomDays()">
                <option value="lifetime">👑 Gói Vĩnh Viễn (Lifetime - 09/09/9999)</option>
                <option value="1y">📅 Gói 1 Năm (365 ngày)</option>
                <option value="6m">📅 Gói 6 Tháng (180 ngày)</option>
                <option value="3m">📅 Gói 3 Tháng (90 ngày)</option>
                <option value="1m">📅 Gói 1 Tháng (30 ngày)</option>
                <option value="custom">⚙️ Gói Tùy Chỉnh (Nhập số ngày cụ thể)</option>
              </select>
              <input type="number" id="up-custom-days" placeholder="Nhập số ngày..." style="display:none; max-width: 160px;" min="1" value="30">
            </div>

            <div class="form-row">
              <input type="text" id="up-bound-ip" placeholder="IP ghi nhận tùy chọn (Để trống = Tự do đổi Wi-Fi / 4G không mất Gold)...">
            </div>

            <div class="form-row">
              <input type="text" id="up-note" placeholder="Ghi chú (Ví dụ: Khách VIP Facebook, Tặng bạn bè, v.v.)...">
            </div>

            <button class="btn" id="btn-do-upgrade" onclick="doUpgradeGold()" style="width: 100%; padding: 15px; font-size: 15px;">
              <i class="fa-solid fa-bolt"></i> KÍCH HOẠT LOCKET GOLD NGAY
            </button>

            <div id="upgrade-result" class="result-box"></div>
          </div>
        </div>

        <!-- TAB: CỘNG LƯỢT FILTER AI (SHADOWROCKET & DNS) -->
        <div id="tab-ai-credits" class="tab-pane">
          <div class="card" style="max-width: 760px; margin: 0 auto 20px;">
            <div class="card-title" style="color: #c084fc;"><i class="fa-solid fa-wand-magic-sparkles"></i> Nạp Lượt Filter AI (Khách DNS)</div>
            <p style="font-size: 13.5px; color: var(--text-muted); margin-bottom: 20px; line-height: 1.6;">
              Dành cho khách mua lượt dùng hiệu ứng AI (Hoạt hình 3D, Anime, Shrek, Kuromi, Đổi mặt...). Không cần phải kích hoạt DNS Gold trước. Hệ thống tự động phân giải tài khoản Locket, gắn nhãn phân loại và nạp lượt ngay lập tức!
            </p>

            <div class="form-row">
              <input type="text" id="ai-target" placeholder="Nhập Link locket.cam/... hoặc @username hoặc UID khách hàng...">
            </div>

            <div class="form-row" style="display:flex; gap:12px;">
              <select id="ai-platform" style="flex: 1;">
                <option value="dns" selected>🌐 Khách dùng DNS Locket Gold</option>
              </select>
              <input type="number" id="ai-amount" placeholder="Số lượt cộng..." style="flex: 1;" min="1" value="20">
            </div>

            <div style="display:flex; gap:8px; margin-bottom:15px; flex-wrap:wrap;">
              <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('ai-amount').value = 10">+10 lượt</button>
              <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('ai-amount').value = 20">+20 lượt</button>
              <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('ai-amount').value = 50">+50 lượt</button>
              <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('ai-amount').value = 100">+100 lượt</button>
            </div>

            <div class="form-row">
              <input type="text" id="ai-note" placeholder="Ghi chú (Ví dụ: Khách Zalo 50k, Mua lẻ AI, v.v.)...">
            </div>

            <button class="btn" id="btn-do-ai" onclick="doTopupAiCredits()" style="width: 100%; padding: 15px; font-size: 15px; background: linear-gradient(135deg, #9333ea, #a855f7); color: #fff;">
              <i class="fa-solid fa-wand-magic-sparkles"></i> NẠP LƯỢT FILTER AI NGAY
            </button>

            <div id="ai-result" class="result-box"></div>
          </div>
        </div>

        <!-- TAB 3: THỐNG KÊ CỘNG TÁC VIÊN (CTV) -->
        <div id="tab-ctvs" class="tab-pane">
          <div class="card">
            <div class="card-header">
              <div class="card-title">
                <i class="fa-solid fa-users-gear"></i> Danh Sách Cộng Tác Viên & Hiệu Suất Nâng Gold
              </div>
              <button class="btn btn-secondary btn-sm" onclick="fetchCtvs()">
                <i class="fa-solid fa-rotate"></i> Cập Nhật
              </button>
            </div>

            <div class="table-responsive">
              <table>
                <thead>
                  <tr>
                    <th>Tên Cộng Tác Viên</th>
                    <th>Telegram Username</th>
                    <th>Telegram ID</th>
                    <th>Số Khách Đã Nâng</th>
                    <th>Số Dư Điểm</th>
                    <th>Vai Trò</th>
                    <th style="text-align: right;">Hành Động</th>
                  </tr>
                </thead>
                <tbody id="ctv-tbody">
                  <tr><td colspan="7" style="text-align:center; padding:30px; color:var(--text-muted);">Đang tải dữ liệu CTV...</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- TAB 4: TRA CỨU LOCKET -->
        <div id="tab-check" class="tab-pane">
          <div class="card" style="max-width: 760px; margin: 0 auto 20px;">
            <div class="card-title"><i class="fa-solid fa-id-card"></i> Tra Cứu Thông Tin Tài Khoản Locket & RevenueCat</div>
            <p style="font-size: 13px; color: var(--text-muted); margin-bottom: 18px;">
              Kiểm tra tình trạng tài khoản trên hệ thống NoDNS cục bộ cũng như đối soát với máy chủ RevenueCat thật.
            </p>
            <div class="form-row">
              <input type="text" id="check-target" placeholder="Nhập username, link kết bạn hoặc UID Locket...">
              <button class="btn" onclick="doCheckUser()"><i class="fa-solid fa-search"></i> Kiểm Tra Ngay</button>
            </div>
            <div id="check-result" class="result-box"></div>
          </div>
        </div>

        <!-- TAB 5: HỆ THỐNG & SAO LƯU -->
        <div id="tab-settings" class="tab-pane">
          <div class="card" style="max-width: 800px; margin: 0 auto 20px;">
            <div class="card-title"><i class="fa-solid fa-sliders"></i> Cài Đặt Chế Độ Hoạt Động NoDNS</div>
            <div style="background: rgba(0,0,0,0.35); padding: 18px; border-radius: 14px; margin-bottom: 20px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
              <div>
                <b style="font-size: 15px; color: #fff;">Chế Độ Cấp Phép NoDNS:</b>
                <div style="font-size: 12.5px; color: var(--text-muted); margin-top: 4px;">
                  - <b>Cho phép tất cả (Blacklist):</b> Mọi máy iPhone cài DNS đều tự có Gold (trừ ai bị Admin bấm Khóa).<br>
                  - <b>Chỉ cấp ai được duyệt (Whitelist):</b> Chỉ những ai do CTV hoặc Admin thêm vào danh sách mới có Gold.
                </div>
              </div>
              <button class="btn btn-secondary" onclick="toggleDnsMode()"><i class="fa-solid fa-toggle-on"></i> Đổi Chế Độ</button>
            </div>

            <div class="card-title" style="margin-top: 24px;"><i class="fa-solid fa-wand-magic-sparkles"></i> Cấu Hình Kira AI Camera Filter</div>
            <div style="background: rgba(0,0,0,0.35); padding: 18px; border-radius: 14px; margin-bottom: 20px;">
              <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 12px; flex-wrap:wrap; gap:10px;">
                <div>
                  <b style="font-size: 15px; color: #fff;">Kira AI Image Generation Engine:</b>
                  <div style="font-size: 12.5px; color: var(--text-muted); margin-top: 4px;">
                    Tạo ảnh bộ lọc camera Locket bằng mô hình <b>kira-2.5-image</b> của Kira AI Platform.
                  </div>
                </div>
                <span id="kira-status-badge" class="badge badge-success">🟢 Đang hoạt động</span>
              </div>
              <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
                <input type="password" id="kira-key-input" placeholder="Nhập Kira AI API Token (kira_...)" style="flex:1; min-width:280px; padding:10px 14px; border-radius:10px; background:rgba(0,0,0,0.4); border:1px solid var(--border); color:#fff;" />
                <button class="btn btn-primary" onclick="saveKiraKey()"><i class="fa-solid fa-floppy-disk"></i> Lưu Kira API Key</button>
                <button class="btn btn-secondary" onclick="testKiraConnection()"><i class="fa-solid fa-bolt"></i> Test Kết Nối Kira</button>
              </div>
              <div id="kira-test-msg" style="margin-top: 10px; font-size: 12.5px; display: none;"></div>
            </div>
                <span id="gemini-status-badge" class="badge badge-success">🟢 Đang hoạt động</span>
              </div>
              <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
                <input type="password" id="gemini-key-input" placeholder="Nhập Google Gemini API Key (AIzaSy...)" style="flex:1; min-width:280px; padding:10px 14px; border-radius:10px; background:rgba(0,0,0,0.4); border:1px solid var(--border); color:#fff;" />
                <button class="btn btn-primary" onclick="saveGeminiKey()"><i class="fa-solid fa-floppy-disk"></i> Lưu API Key</button>
                <button class="btn btn-secondary" onclick="testGeminiConnection()"><i class="fa-solid fa-bolt"></i> Test Gemini</button>
              </div>
              <div id="gemini-test-msg" style="margin-top: 10px; font-size: 12.5px; display: none;"></div>
            </div>

            <div class="card-title" style="margin-top: 24px;"><i class="fa-solid fa-image"></i> Ảnh & Lời Chào Mừng Khi Vào Locket</div>
            <div style="background: rgba(0,0,0,0.35); padding: 18px; border-radius: 14px; margin-bottom: 20px;">
              <div style="display:flex; gap:16px; align-items:center; flex-wrap:wrap; margin-bottom:14px;">
                <img id="welcome-preview-img" src="" style="width:76px; height:76px; border-radius:14px; object-fit:cover; border:1px solid var(--border); background:#111;">
                <div style="flex:1; min-width:220px;">
                  <div style="font-size:13px; color:var(--text-muted); margin-bottom:6px;">Chọn ảnh chào mừng mới từ máy (PNG/JPG):</div>
                  <input type="file" id="welcome-file-input" accept="image/*" style="width:100%; padding:8px; background:rgba(0,0,0,0.4); border:1px solid var(--border); border-radius:10px; color:#fff;">
                </div>
              </div>
              <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:10px;">
                <input type="text" id="welcome-tag-input" placeholder="Nhãn (VD: LOCKET GOLD)">
                <input type="text" id="welcome-title-input" placeholder="Tiêu đề (VD: Welcome to Locket Gold!)">
              </div>
              <div style="display:grid; grid-template-columns:2fr 1fr; gap:10px; margin-bottom:12px;">
                <input type="text" id="welcome-body-input" placeholder="Nội dung lời chào...">
                <input type="text" id="welcome-btn-input" placeholder="Chữ nút (VD: Xong)">
              </div>
              <button class="btn" onclick="saveWelcomeConfig()"><i class="fa-solid fa-floppy-disk"></i> Lưu Ảnh Chào Mừng Locket</button>
            </div>

            <div class="card-title"><i class="fa-solid fa-database"></i> Sao Lưu & Phục Hồi Dữ Liệu Users</div>
            <div style="display: flex; gap: 12px; margin-bottom: 16px;">
              <a href="/api/admin/export-users" class="btn" download><i class="fa-solid fa-download"></i> Tải Về File users_db.json</a>
            </div>

            <div style="margin-top: 14px;">
              <label style="font-size: 13px; color: var(--text-muted); display: block; margin-bottom: 8px;">
                Đồng bộ nhanh file JSON (Paste nội dung users_db.json vào đây và bấm Đồng Bộ):
              </label>
              <textarea id="sync-json-input" rows="5" placeholder='{"config": {"mode": "all_active"}, "users": {...}}' style="width:100%; font-family:monospace; font-size:12px;"></textarea>
              <div style="margin-top: 10px; display:flex; justify-content:flex-end;">
                <button class="btn btn-secondary btn-sm" onclick="doSyncDb()"><i class="fa-solid fa-cloud-arrow-up"></i> Ghi Đè & Đồng Bộ Cơ Sở Dữ Liệu</button>
              </div>
            </div>
          </div>
        </div>

      </div>

      <!-- MODAL CHỈNH SỬA / GIA HẠN NGƯỜI DÙNG -->
      <div id="edit-modal" class="modal-overlay">
        <div class="modal-card">
          <button class="modal-close" onclick="closeEditModal()">&times;</button>
          <div class="card-title" style="margin-bottom: 14px;">
            <i class="fa-solid fa-pen-to-square"></i> Chỉnh Sửa & Gia Hạn Gói Gold
          </div>

          <div style="display: flex; align-items: center; gap: 14px; margin-bottom: 20px; padding: 12px; background: rgba(0,0,0,0.3); border-radius: 12px;">
            <img id="modal-avatar" src="" class="avatar-img" onerror="this.src='https://locket.cam/favicon.ico'">
            <div>
              <b id="modal-name" style="font-size: 16px; color:#fff;"></b>
              <div style="font-size: 12px; color: var(--text-muted); margin-top: 2px;">
                UID: <code id="modal-uid" style="color:#ffd700;"></code>
              </div>
            </div>
          </div>

          <div style="margin-bottom: 14px;">
            <label style="font-size: 12.5px; color: var(--text-muted); display:block; margin-bottom: 6px;">Tên hiển thị / Username:</label>
            <input type="text" id="modal-edit-name" style="width: 100%;">
          </div>

          <div style="margin-bottom: 14px;">
            <label style="font-size: 12.5px; color: var(--text-muted); display:block; margin-bottom: 6px;">Gói dịch vụ:</label>
            <input type="text" id="modal-edit-package" style="width: 100%;">
          </div>

          <div style="margin-bottom: 14px;">
            <label style="font-size: 12.5px; color: var(--text-muted); display:block; margin-bottom: 6px;">Gia hạn nhanh:</label>
            <div style="display: flex; gap: 8px; flex-wrap: wrap;">
              <button class="btn btn-secondary btn-sm" onclick="quickExtendDays(30)">+30 Ngày</button>
              <button class="btn btn-secondary btn-sm" onclick="quickExtendDays(90)">+90 Ngày</button>
              <button class="btn btn-secondary btn-sm" onclick="quickExtendDays(365)">+1 Năm</button>
              <button class="btn btn-secondary btn-sm" onclick="quickExtendDays(0)">Vĩnh Viễn</button>
            </div>
          </div>

          <div style="margin-bottom: 14px;">
            <label style="font-size: 12.5px; color: var(--text-muted); display:block; margin-bottom: 6px;">Hạn sử dụng (ISO 8601):</label>
            <input type="text" id="modal-edit-exp" style="width: 100%;">
          </div>

          <div style="margin-bottom: 14px;">
            <label style="font-size: 12.5px; color: var(--text-muted); display:block; margin-bottom: 6px;">IP Ghi Nhận (Để trống = Không khóa IP, dùng mọi mạng Wi-Fi / 4G):</label>
            <input type="text" id="modal-edit-ip" placeholder="Ví dụ: 125.212.158.185" style="width: 100%;">
          </div>

          <div style="margin-bottom: 20px;">
            <label style="font-size: 12.5px; color: var(--text-muted); display:block; margin-bottom: 6px;">Ghi chú:</label>
            <input type="text" id="modal-edit-note" style="width: 100%;">
          </div>

          <div style="display:flex; justify-content: flex-end; gap: 10px;">
            <button class="btn btn-secondary" onclick="closeEditModal()">Hủy</button>
            <button class="btn" onclick="saveUserEdit()"><i class="fa-solid fa-floppy-disk"></i> Lưu Thay Đổi</button>
          </div>
        </div>
      </div>

      <!-- TOAST CONTAINER -->
      <div id="toast-container"></div>

      <script>
        let allUsers = {};
        let currentMode = "all_active";
        let ctvsList = [];
        let editingUid = null;

        // =====================================================================
        // AUTHENTICATION & SECURITY (MẬT KHẨU VPS ADMIN)
        // =====================================================================
        function togglePasswordVisibility() {
          const input = document.getElementById('admin-password-input');
          const icon = document.getElementById('pwd-eye-icon');
          if (input.type === 'password') {
            input.type = 'text';
            icon.className = 'fa-solid fa-eye-slash';
          } else {
            input.type = 'password';
            icon.className = 'fa-solid fa-eye';
          }
        }

        function shakeLoginCard() {
          const card = document.getElementById('login-card-box');
          if (card) {
            card.classList.remove('shake');
            void card.offsetWidth;
            card.classList.add('shake');
          }
        }

        function getAuthHeaders(extra = {}) {
          const token = localStorage.getItem('admin_token') || '';
          return {
            'Authorization': 'Bearer ' + token,
            'X-Admin-Token': token,
            ...extra
          };
        }

        async function adminFetch(url, options = {}) {
          options.headers = getAuthHeaders(options.headers || {});
          options.credentials = 'include';
          const res = await fetch(url, options);
          if (res.status === 401) {
            showToast("Phiên đăng nhập hết hạn hoặc yêu cầu mật khẩu Admin!", "error");
            doLogout();
            throw new Error("Unauthorized");
          }
          return res;
        }

        async function doLogin(e) {
          if (e) e.preventDefault();
          const input = document.getElementById('admin-password-input');
          const pwd = input.value.trim();
          const errBox = document.getElementById('login-error-msg');
          const btn = document.getElementById('btn-login-submit');

          if (!pwd) {
            errBox.innerText = 'Vui lòng nhập mật khẩu Admin!';
            errBox.style.display = 'block';
            input.focus();
            return;
          }

          btn.disabled = true;
          btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang xác thực...';
          errBox.style.display = 'none';

          try {
            const res = await fetch('/api/admin/login', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              credentials: 'include',
              body: JSON.stringify({ password: pwd })
            });
            const data = await res.json();
            if (res.ok && data.success) {
              localStorage.setItem('admin_token', data.token);
              document.getElementById('login-overlay').style.display = 'none';
              document.getElementById('admin-dashboard').style.display = 'block';
              showToast('Đăng nhập quản trị thành công!', 'success');
              fetchUsers();
              fetchCtvs();
            } else {
              errBox.innerText = data.error || 'Mật khẩu không chính xác!';
              errBox.style.display = 'block';
              input.value = '';
              input.focus();
              shakeLoginCard();
            }
          } catch (err) {
            errBox.innerText = 'Lỗi kết nối máy chủ: ' + err.message;
            errBox.style.display = 'block';
          } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-key"></i> Đăng Nhập Quản Trị';
          }
        }

        async function checkAuthAndInit() {
          const token = localStorage.getItem('admin_token');
          try {
            const res = await fetch('/api/admin/auth-check', {
              headers: getAuthHeaders(),
              credentials: 'include'
            });
            if (res.ok) {
              const data = await res.json();
              if (data.authenticated) {
                document.getElementById('login-overlay').style.display = 'none';
                document.getElementById('admin-dashboard').style.display = 'block';
                fetchUsers();
                fetchCtvs();
                loadKiraStatus();
                loadWelcomeConfig();
                return;
              }
            }
          } catch (e) {}

          // Hiện màn hình login nếu chưa xác thực
          document.getElementById('login-overlay').style.display = 'flex';
          document.getElementById('admin-dashboard').style.display = 'none';
          setTimeout(() => {
            const input = document.getElementById('admin-password-input');
            if (input) input.focus();
          }, 200);
        }

        async function doLogout() {
          try {
            await fetch('/api/admin/logout', { method: 'POST', credentials: 'include' });
          } catch (e) {}
          localStorage.removeItem('admin_token');
          document.getElementById('admin-dashboard').style.display = 'none';
          document.getElementById('login-overlay').style.display = 'flex';
          const input = document.getElementById('admin-password-input');
          if (input) {
            input.value = '';
            input.focus();
          }
          showToast('Đã đăng xuất an toàn.', 'info');
        }

        function showToast(msg, type = 'info') {
          const container = document.getElementById('toast-container');
          const toast = document.createElement('div');
          toast.className = 'toast';
          const icon = type === 'success' ? 'fa-circle-check' : type === 'error' ? 'fa-circle-xmark' : 'fa-bell';
          const color = type === 'success' ? '#34d399' : type === 'error' ? '#f87171' : '#ffd700';
          toast.innerHTML = `<i class="fa-solid ${icon}" style="color:${color}; font-size:16px;"></i> <span>${msg}</span>`;
          container.appendChild(toast);
          setTimeout(() => { toast.remove(); }, 3500);
        }

        function copyUid(uid) {
          navigator.clipboard.writeText(uid).then(() => {
            showToast(`Đã sao chép UID: ${uid}`, 'success');
          }).catch(() => {
            prompt("Sao chép UID:", uid);
          });
        }

        function switchTab(tabId) {
          document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
          document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
          event.currentTarget.classList.add('active');
          document.getElementById(tabId).classList.add('active');

          if (tabId === 'tab-users') fetchUsers();
          if (tabId === 'tab-ctvs') fetchCtvs();
        }

        function toggleCustomDays() {
          const pkg = document.getElementById('up-package').value;
          const customInput = document.getElementById('up-custom-days');
          customInput.style.display = pkg === 'custom' ? 'block' : 'none';
        }

        // =====================================================================
        // DATA FETCHING & RENDERING
        // =====================================================================
        async function fetchUsers() {
          try {
            const res = await adminFetch('/api/admin/users');
            const data = await res.json();
            allUsers = data.users || {};
            currentMode = data.config?.mode || "all_active";
            updateModeDisplay();
            applyFilters();
            fetchStats();
          } catch (e) {
            console.error(e);
            showToast("Lỗi tải danh sách users: " + e.message, "error");
          }
        }

        async function fetchStats() {
          try {
            const res = await adminFetch('/api/admin/stats');
            const s = await res.json();
            document.getElementById('stat-total').innerText = s.total || 0;
            document.getElementById('stat-active').innerText = s.active || 0;
            document.getElementById('stat-ctv').innerText = s.by_ctv || 0;
            document.getElementById('stat-admin').innerText = s.by_admin || 0;
            document.getElementById('stat-expired').innerText = (s.blocked || 0) + (s.expired || 0);
            document.getElementById('tab-users-count').innerText = s.total || 0;
          } catch (e) { console.error(e); }
        }

        async function fetchCtvs() {
          try {
            const res = await adminFetch('/api/admin/ctvs');
            const data = await res.json();
            ctvsList = data.ctvs || [];
            document.getElementById('tab-ctv-count').innerText = ctvsList.length;

            const tbody = document.getElementById('ctv-tbody');
            if (ctvsList.length === 0) {
              tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:30px; color:var(--text-muted);">Chưa có cộng tác viên nào trong ctv_db.json.</td></tr>';
              return;
            }

            tbody.innerHTML = '';
            ctvsList.forEach(c => {
              const tr = document.createElement('tr');
              tr.innerHTML = `
                <td>
                  <div style="font-weight:700; color:#fff;">${c.name || 'Không tên'}</div>
                  <div style="font-size:12px; color:var(--text-muted);">${c.created_at || ''}</div>
                </td>
                <td>
                  ${c.username ? `<a href="https://t.me/${c.username}" target="_blank" style="color:#60a5fa; text-decoration:none;">@${c.username}</a>` : '<span style="color:var(--text-muted);">-</span>'}
                </td>
                <td><code style="font-size:11.5px; background:rgba(0,0,0,0.4); padding:3px 6px; border-radius:6px; color:#ffd700;">${c.id}</code></td>
                <td>
                  <span class="badge ${c.users_count > 0 ? 'badge-active' : 'badge-pkg'}">
                    <i class="fa-solid fa-crown"></i> ${c.users_count || 0} khách
                  </span>
                </td>
                <td><b>${(c.points || 0).toLocaleString()}</b> <span style="font-size:11px; color:var(--text-muted);">điểm</span></td>
                <td>
                  ${c.is_admin ? '<span class="badge badge-admin"><i class="fa-solid fa-crown"></i> Admin</span>' : '<span class="badge badge-ctv"><i class="fa-solid fa-user"></i> CTV</span>'}
                </td>
                <td style="text-align: right;">
                  <button class="btn btn-secondary btn-sm" onclick="filterByCtv('${c.id}', '${c.name || c.username || c.id}')">
                    <i class="fa-solid fa-filter"></i> Xem Khách
                  </button>
                </td>
              `;
              tbody.appendChild(tr);
            });
          } catch (e) {
            console.error(e);
            showToast("Lỗi tải danh sách CTV", "error");
          }
        }

        function filterByCtv(ctvId, ctvName) {
          switchTab('tab-users');
          document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
          document.querySelector('.tab-btn:first-child').classList.add('active');
          document.getElementById('user-search').value = ctvId;
          applyFilters();
          showToast(`Đang lọc khách hàng của CTV: ${ctvName}`, "info");
        }

        function updateModeDisplay() {
          const badge = document.getElementById('mode-badge');
          const txt = document.getElementById('dns-mode-text');
          if (currentMode === "all_active") {
            badge.className = "mode-badge mode-all";
            txt.innerText = "Chế độ: Cho phép tất cả (Blacklist)";
          } else {
            badge.className = "mode-badge mode-white";
            txt.innerText = "Chế độ: Chỉ cấp ai duyệt (Whitelist)";
          }
        }

        function formatRemainingDays(expStr) {
          if (!expStr || expStr.startsWith('9999')) {
            return '<span class="badge badge-admin"><i class="fa-solid fa-infinity"></i> Vĩnh Viễn</span>';
          }
          if (expStr === 'expired') {
            return '<span class="badge badge-expired"><i class="fa-solid fa-clock-rotate-left"></i> Đã Hết Hạn</span>';
          }
          try {
            const expDate = new Date(expStr);
            if (isNaN(expDate.getTime())) return `<span class="badge badge-pkg">${expStr}</span>`;
            const now = new Date();
            const diffMs = expDate - now;
            const diffDays = Math.ceil(diffMs / (1000 * 60 * 60 * 24));
            const formattedDate = expDate.toLocaleDateString('vi-VN');

            if (diffDays <= 0) {
              return `<span class="badge badge-expired"><i class="fa-solid fa-clock-rotate-left"></i> Hết hạn (${formattedDate})</span>`;
            } else if (diffDays <= 7) {
              return `<span class="badge badge-expired"><i class="fa-solid fa-hourglass-half"></i> Còn ${diffDays} ngày (${formattedDate})</span>`;
            } else {
              return `<span class="badge badge-active"><i class="fa-solid fa-calendar-check"></i> Còn ${diffDays} ngày (${formattedDate})</span>`;
            }
          } catch (e) {
            return `<span class="badge badge-pkg">${expStr}</span>`;
          }
        }

        function applyFilters() {
          const q = (document.getElementById('user-search').value || '').trim().toLowerCase();
          const stFilter = document.getElementById('filter-status').value;
          const plFilter = document.getElementById('filter-platform') ? document.getElementById('filter-platform').value : 'all';
          const crFilter = document.getElementById('filter-creator').value;

          const uids = Object.keys(allUsers);
          const tbody = document.getElementById('users-tbody');

          const filtered = uids.filter(uid => {
            const u = allUsers[uid];
            const name = (u.name || '').toLowerCase();
            const note = (u.note || '').toLowerCase();
            const cName = (u.created_by_name || '').toLowerCase();
            const cId = String(u.created_by || '').toLowerCase();
            const pkg = (u.package_name || '').toLowerCase();

            // Search query filter
            if (q) {
              const matchQ = uid.toLowerCase().includes(q) || name.includes(q) || note.includes(q) || cName.includes(q) || cId.includes(q) || pkg.includes(q);
              if (!matchQ) return false;
            }

            // Platform filter
            if (plFilter !== 'all') {
              const isShadow = (u.client_type === 'shadowrocket' || u.package_id === 'shadowrocket' || (u.package_name || '').includes('Shadow') || (u.note || '').toLowerCase().includes('shadow'));
              if (plFilter === 'shadowrocket' && !isShadow) return false;
              if (plFilter === 'dns' && isShadow) return false;
            }

            // Status filter
            if (stFilter !== 'all') {
              if (stFilter === 'expired' && !u.is_expired && u.status !== 'expired') return false;
              if (stFilter === 'blocked' && u.status !== 'blocked') return false;
              if (stFilter === 'active' && (u.status !== 'active' || u.is_expired)) return false;
            }

            // Creator filter
            if (crFilter !== 'all') {
              const isAdmin = u.creator_is_admin || cId === 'admin' || cName === 'admin' || !u.created_by;
              if (crFilter === 'admin' && !isAdmin) return false;
              if (crFilter === 'ctv' && isAdmin) return false;
            }

            return true;
          });

          if (filtered.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" style="text-align:center; padding:36px; color:var(--text-muted);"><i class="fa-solid fa-box-open" style="font-size:24px; margin-bottom:8px; display:block;"></i> Không tìm thấy người dùng nào phù hợp.</td></tr>';
            return;
          }

          tbody.innerHTML = '';
          filtered.reverse().forEach(uid => {
            const u = allUsers[uid];
            const isActive = u.status === 'active' && !u.is_expired;
            const isBlocked = u.status === 'blocked';
            const isExp = u.is_expired || u.status === 'expired';
            const isShadow = (u.client_type === 'shadowrocket' || u.package_id === 'shadowrocket' || (u.package_name || '').includes('Shadow') || (u.note || '').toLowerCase().includes('shadow'));

            const isAdminCreator = u.creator_is_admin || String(u.created_by).toLowerCase() === 'admin' || (u.created_by_name || '').toLowerCase() === 'admin' || !u.created_by;

            const tr = document.createElement('tr');
            tr.innerHTML = `
              <td>
                <div class="user-cell">
                  <img src="${u.avatar || 'https://locket.cam/favicon.ico'}" class="avatar-img" onerror="this.src='https://locket.cam/favicon.ico'">
                  <div>
                    <div class="user-name-title">
                      @${u.name || 'khach_hang'}
                      ${isShadow 
                        ? `<span class="badge" style="background:#7c3aed; color:#fff; font-size:10px; padding:2px 6px; border-radius:4px; margin-left:4px;"><i class="fa-solid fa-mobile-screen"></i> Shadow</span>`
                        : `<span class="badge" style="background:#0284c7; color:#fff; font-size:10px; padding:2px 6px; border-radius:4px; margin-left:4px;"><i class="fa-solid fa-globe"></i> DNS</span>`
                      }
                      ${u.frame ? `<span class="badge-frame"><i class="fa-solid fa-image"></i> Khung</span>` : ''}
                    </div>
                    <div class="user-sub">${u.created_at ? new Date(u.created_at).toLocaleDateString('vi-VN') : 'Kích hoạt gần đây'}</div>
                  </div>
                </div>
              </td>

              <td>
                <span class="uid-code">
                  ${uid.length > 18 ? uid.slice(0, 10) + '...' + uid.slice(-6) : uid}
                  <i class="fa-regular fa-copy btn-copy" title="Sao chép UID" onclick="copyUid('${uid}')"></i>
                </span>
                <div style="font-size:11px; margin-top:4px; color:${u.bound_ip ? '#34d399' : '#94a3b8'};">
                  ${u.bound_ip ? `<i class="fa-solid fa-lock"></i> IP: ${u.bound_ip}` : `<i class="fa-solid fa-lock-open"></i> Chưa khóa IP`}
                </div>
              </td>

              <td>
                ${isAdminCreator 
                  ? '<span class="badge badge-admin"><i class="fa-solid fa-crown"></i> Admin</span>'
                  : `<span class="badge badge-ctv"><i class="fa-solid fa-user-tie"></i> ${u.created_by_name || 'CTV'}</span><div style="font-size:11px; color:var(--text-muted); margin-top:2px;">ID: ${u.created_by}</div>`
                }
              </td>

              <td>
                <span class="badge badge-pkg">${u.package_name || 'Gói Vĩnh Viễn'}</span>
                <div style="font-size:11px; color:#38bdf8; margin-top:4px; font-weight:700;"><i class="fa-solid fa-wand-magic-sparkles"></i> AI: ${(u.ai_credits || 0)} lượt</div>
              </td>

              <td>
                ${formatRemainingDays(u.expires_at)}
              </td>

              <td>
                ${isActive 
                  ? '<span class="badge badge-active"><i class="fa-solid fa-check"></i> Đang Có Gold</span>'
                  : isBlocked
                    ? '<span class="badge badge-blocked"><i class="fa-solid fa-ban"></i> Đã Khóa</span>'
                    : '<span class="badge badge-expired"><i class="fa-solid fa-clock-rotate-left"></i> Hết Hạn</span>'
                }
              </td>

              <td style="max-width: 180px;">
                <div style="font-size: 12px; color: var(--text-muted); text-overflow: ellipsis; overflow: hidden; white-space: nowrap;" title="${u.note || ''}">
                  ${u.note || '<span style="opacity:0.4;">-</span>'}
                </div>
              </td>

              <td style="text-align: right; white-space: nowrap;">
                <div style="display: inline-flex; gap: 6px;">
                  <button class="btn btn-sm" onclick="downloadUserMobileconfig('${uid}')" title="Tải file DNS riêng (.mobileconfig)" style="background: rgba(255, 215, 0, 0.2); border: 1px solid rgba(255, 215, 0, 0.45); color: #ffd700;"><i class="fa-solid fa-download"></i> DNS</button>
                  <button class="btn btn-secondary btn-sm" onclick="resetUserIp('${uid}')" title="Mở khóa / Đổi IP máy"><i class="fa-solid fa-network-wired"></i></button>
                  <button class="btn btn-secondary btn-sm" onclick="addAiCreditsPrompt('${uid}')" title="Cộng lượt Filter AI" style="background: rgba(168, 85, 247, 0.2); border: 1px solid rgba(168, 85, 247, 0.4); color: #c084fc;"><i class="fa-solid fa-wand-magic-sparkles"></i> +AI</button>
                  ${isActive
                    ? `<button class="btn btn-danger btn-sm" onclick="toggleUserStatus('${uid}', 'blocked')" title="Khóa tài khoản"><i class="fa-solid fa-lock"></i></button>`
                    : `<button class="btn btn-success btn-sm" onclick="toggleUserStatus('${uid}', 'active')" title="Kích hoạt lại Gold"><i class="fa-solid fa-unlock"></i></button>`
                  }
                  <button class="btn btn-secondary btn-sm" onclick="openEditModal('${uid}')" title="Gia hạn / Chỉnh sửa"><i class="fa-solid fa-pen-to-square"></i></button>
                  <button class="btn btn-danger btn-sm" onclick="deleteUser('${uid}')" title="Xóa vĩnh viễn"><i class="fa-solid fa-trash"></i></button>
                </div>
              </td>
            `;
            tbody.appendChild(tr);
          });
        }

        async function addAiCreditsPrompt(uid) {
          const val = prompt('Nhập số lượt Filter AI muốn cộng thêm (ví dụ: 7, 15, 50) hoặc số âm để trừ:', '7');
          if (val === null) return;
          const delta = parseInt(val, 10);
          if (isNaN(delta) || delta === 0) return alert('Số lượt không hợp lệ!');
          try {
            const res = await adminFetch('/api/admin/users/ai-credits', {
              method: 'POST',
              body: JSON.stringify({ uid: uid, delta: delta, note: 'Admin web dashboard' })
            });
            const data = await res.json();
            if (res.ok && data.success) {
              alert('Đã cập nhật! Số lượt AI hiện tại: ' + data.ai_credits + ' lượt');
              fetchUsers();
            } else {
              alert(data.detail || 'Lỗi cập nhật lượt AI');
            }
          } catch (e) {
            alert('Lỗi kết nối server');
          }
        }

        // =====================================================================
        // ACTIONS (UPGRADE, TOGGLE, DELETE, EDIT, MODE)
        // =====================================================================
        async function doUpgradeGold() {
          const target = document.getElementById('up-target').value.trim();
          const pkg = document.getElementById('up-package').value;
          const customDays = document.getElementById('up-custom-days').value.trim();
          const boundIp = document.getElementById('up-bound-ip').value.trim();
          const note = document.getElementById('up-note').value.trim();
          const resBox = document.getElementById('upgrade-result');
          const btn = document.getElementById('btn-do-upgrade');

          if (!target) {
            alert("Vui lòng nhập Link mời Locket hoặc Username hoặc UID!");
            return;
          }

          btn.disabled = true;
          btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kích hoạt...';
          resBox.style.display = 'block';
          resBox.className = 'result-box';
          resBox.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang phân giải tài khoản và kích hoạt Gold...';

          try {
            const payload = {
              target: target,
              package: pkg,
              days: pkg === 'custom' ? parseInt(customDays) || 30 : null,
              allowed_ip: boundIp,
              note: note,
              created_by: "admin",
              created_by_name: "Admin"
            };

            const res = await adminFetch('/api/admin/upgrade-gold', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify(payload)
            });
            const data = await res.json();

            if (data.success) {
              resBox.className = 'result-box result-success';
              const u = data.user;
              resBox.innerHTML = `
                <div style="display:flex; align-items:center; gap:16px; flex-wrap:wrap;">
                  <img src="${u.avatar || 'https://locket.cam/favicon.ico'}" style="width:52px; height:52px; border-radius:50%; border:2px solid #34d399; object-fit:cover;">
                  <div style="flex:1; min-width:220px;">
                    <b style="font-size:16px; color:#fff;">${data.message}</b>
                    <div style="font-size:13px; margin-top:4px; color:#e2e8f0;">
                      Tài khoản: <b>@${u.username}</b> | UID: <code>${u.uid}</code>
                    </div>
                    <div style="font-size:12px; margin-top:2px; color:#a7f3d0;">
                      Gói: <b>${u.package_name}</b> | Hạn dùng: <b>${u.expires_at}</b> | IP: <b>${u.bound_ip || 'Không giới hạn (Wi-Fi & 4G)'}</b>
                    </div>
                  </div>
                  <button class="btn btn-sm" onclick="downloadUserMobileconfig('${u.uid}')" style="background: var(--gold-btn); color:#000; font-weight:700;">
                    <i class="fa-solid fa-download"></i> Tải DNS Riêng (.mobileconfig)
                  </button>
                </div>
              `;
              document.getElementById('up-target').value = '';
              document.getElementById('up-bound-ip').value = '';
              document.getElementById('up-note').value = '';
              showToast(`Đã nâng cấp Gold thành công cho @${u.username}!`, "success");
              fetchUsers();
            } else {
              resBox.className = 'result-box result-error';
              resBox.innerHTML = `<i class="fa-solid fa-circle-xmark"></i> ${data.detail || data.error || 'Nâng cấp thất bại'}`;
              showToast(data.detail || "Nâng cấp thất bại", "error");
            }
          } catch (e) {
            resBox.className = 'result-box result-error';
            resBox.innerHTML = `<i class="fa-solid fa-circle-xmark"></i> Lỗi: ${e.message}`;
            showToast("Lỗi kết nối máy chủ", "error");
          } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-bolt"></i> KÍCH HOẠT LOCKET GOLD NGAY';
          }
        }

        async function doTopupAiCredits() {
          const target = document.getElementById('ai-target').value.trim();
          const platform = document.getElementById('ai-platform').value;
          const amount = parseInt(document.getElementById('ai-amount').value.trim(), 10);
          const note = document.getElementById('ai-note').value.trim();
          const resBox = document.getElementById('ai-result');
          const btn = document.getElementById('btn-do-ai');

          if (!target) {
            alert("Vui lòng nhập Link mời Locket hoặc Username hoặc UID của khách!");
            return;
          }
          if (isNaN(amount) || amount <= 0) {
            alert("Vui lòng nhập số lượt AI hợp lệ (lớn hơn 0)!");
            return;
          }

          btn.disabled = true;
          btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang nạp lượt AI...';
          resBox.style.display = 'block';
          resBox.className = 'result-box';
          resBox.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang phân giải tài khoản và cập nhật số lượt...';

          try {
            const payload = {
              target: target,
              delta: amount,
              client_type: platform,
              note: note || (platform === 'shadowrocket' ? 'Khách mua lượt AI Shadowrocket' : 'Khách mua lượt AI DNS')
            };

            const res = await adminFetch('/api/admin/users/ai-credits', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify(payload)
            });
            const data = await res.json();

            if (data.success) {
              resBox.className = 'result-box result-success';
              const u = data.user || {};
              resBox.innerHTML = `
                <div style="display:flex; align-items:center; gap:16px;">
                  <img src="${data.avatar || u.avatar || 'https://locket.cam/favicon.ico'}" style="width:52px; height:52px; border-radius:50%; border:2px solid #c084fc; object-fit:cover;">
                  <div>
                    <b style="font-size:16px; color:#fff;">Đã nạp thành công +${amount} lượt Filter AI!</b>
                    <div style="font-size:13px; margin-top:4px; color:#e2e8f0;">
                      Tài khoản: <b>@${data.name || u.name || target}</b> | UID: <code>${data.uid}</code>
                    </div>
                    <div style="font-size:13px; margin-top:3px; color:#f3e8ff;">
                      Tổng số lượt hiện có: <b style="color:#38bdf8; font-size:15px;">${data.ai_credits} lượt</b> | Nền tảng: <b>${platform === 'shadowrocket' ? '📱 Shadowrocket' : '🌐 DNS Gold'}</b>
                    </div>
                  </div>
                </div>
              `;
              document.getElementById('ai-target').value = '';
              document.getElementById('ai-note').value = '';
              showToast(`Đã nạp +${amount} lượt AI cho @${data.name || target}!`, "success");
              fetchUsers();
            } else {
              resBox.className = 'result-box result-error';
              resBox.innerHTML = `<i class="fa-solid fa-circle-xmark"></i> ${data.detail || data.message || 'Lỗi xử lý'}`;
              showToast(data.detail || "Không thể nạp lượt AI", "error");
            }
          } catch (e) {
            resBox.className = 'result-box result-error';
            resBox.innerHTML = `<i class="fa-solid fa-circle-xmark"></i> Lỗi: ${e.message}`;
            showToast("Lỗi kết nối máy chủ", "error");
          } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles"></i> NẠP LƯỢT FILTER AI NGAY';
          }
        }

        async function toggleUserStatus(uid, newStatus) {
          try {
            const res = await adminFetch('/api/admin/users/toggle', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ uid: uid, status: newStatus })
            });
            const data = await res.json();
            if (data.success) {
              showToast(newStatus === 'active' ? "Đã mở lại quyền Gold!" : "Đã khóa tài khoản!", newStatus === 'active' ? "success" : "error");
              fetchUsers();
            }
          } catch (e) { showToast(e.message, "error"); }
        }

        async function deleteUser(uid) {
          const user = allUsers[uid];
          const name = user ? `@${user.name}` : uid;
          if (!confirm(`Bạn có chắc chắn muốn xóa vĩnh viễn tài khoản ${name} khỏi hệ thống?`)) return;

          try {
            const res = await adminFetch('/api/admin/users/delete', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ uid: uid })
            });
            const data = await res.json();
            if (data.success) {
              showToast(`Đã xóa ${name} thành công!`, "info");
              fetchUsers();
            }
          } catch (e) { showToast(e.message, "error"); }
        }

        function openEditModal(uid) {
          editingUid = uid;
          const u = allUsers[uid] || {};
          document.getElementById('modal-avatar').src = u.avatar || 'https://locket.cam/favicon.ico';
          document.getElementById('modal-name').innerText = `@${u.name || 'Người dùng'}`;
          document.getElementById('modal-uid').innerText = uid;
          document.getElementById('modal-edit-name').value = u.name || '';
          document.getElementById('modal-edit-package').value = u.package_name || 'Gói Vĩnh Viễn';
          document.getElementById('modal-edit-exp').value = u.expires_at || '9999-09-09T09:09:09Z';
          document.getElementById('modal-edit-ip').value = u.bound_ip || '';
          document.getElementById('modal-edit-note').value = u.note || '';

          document.getElementById('edit-modal').style.display = 'flex';
        }

        function closeEditModal() {
          document.getElementById('edit-modal').style.display = 'none';
          editingUid = null;
        }

        function quickExtendDays(days) {
          if (days === 0) {
            document.getElementById('modal-edit-exp').value = '9999-09-09T09:09:09Z';
            document.getElementById('modal-edit-package').value = 'Gói Vĩnh Viễn';
          } else {
            const now = new Date();
            now.setDate(now.getDate() + days);
            document.getElementById('modal-edit-exp').value = now.toISOString();
            document.getElementById('modal-edit-package').value = `Gói ${days >= 365 ? '1 Năm' : days + ' Ngày'}`;
          }
          showToast(`Đã thiết lập hạn dùng mới!`, "success");
        }

        async function saveUserEdit() {
          if (!editingUid) return;
          const payload = {
            uid: editingUid,
            name: document.getElementById('modal-edit-name').value.trim(),
            package_name: document.getElementById('modal-edit-package').value.trim(),
            expires_at: document.getElementById('modal-edit-exp').value.trim(),
            bound_ip: document.getElementById('modal-edit-ip').value.trim(),
            note: document.getElementById('modal-edit-note').value.trim()
          };

          try {
            const res = await adminFetch('/api/admin/users/update', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (data.success) {
              showToast("Đã lưu thay đổi thành công!", "success");
              closeEditModal();
              fetchUsers();
            } else {
              showToast(data.detail || "Lỗi lưu dữ liệu", "error");
            }
          } catch (e) { showToast(e.message, "error"); }
        }

        async function downloadUserMobileconfig(uid) {
          try {
            const res = await adminFetch(`/api/admin/users/mobileconfig?uid=${encodeURIComponent(uid)}`);
            if (!res.ok) {
              const err = await res.json().catch(() => ({}));
              return showToast(err.detail || 'Không thể tải file DNS', 'error');
            }
            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `LocketGold_${uid.slice(0, 8)}.mobileconfig`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
            showToast('Đã tải file cấu hình DNS riêng!', 'success');
          } catch (e) {
            showToast('Lỗi tải DNS: ' + e.message, 'error');
          }
        }

        async function resetUserIp(uid) {
          const newIp = prompt('Nhập IP mới (hoặc để trống để tự khóa theo IP máy tiếp theo kết nối):', '');
          if (newIp === null) return;
          try {
            const res = await adminFetch('/api/admin/users/reset-ip', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ uid: uid, bound_ip: newIp.trim() })
            });
            const data = await res.json();
            if (data.success) {
              showToast(data.message, 'success');
              fetchUsers();
            } else {
              showToast(data.detail || 'Lỗi cập nhật IP', 'error');
            }
          } catch (e) { showToast(e.message, 'error'); }
        }

        async function toggleDnsMode() {
          const newMode = currentMode === "all_active" ? "whitelist_only" : "all_active";
          try {
            const res = await adminFetch('/api/admin/config', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ mode: newMode })
            });
            const data = await res.json();
            if (data.success) {
              currentMode = data.mode;
              updateModeDisplay();
              showToast(currentMode === "all_active" ? "Đã chuyển sang chế độ Cho phép tất cả (Blacklist)!" : "Đã chuyển sang chế độ Whitelist (Chỉ cấp ai được duyệt)!", "info");
              fetchStats();
            }
          } catch (e) { showToast(e.message, "error"); }
        }

        async function doSyncDb() {
          const val = document.getElementById('sync-json-input').value.trim();
          if (!val) { alert("Vui lòng dán nội dung JSON vào ô!"); return; }
          try {
            const parsed = JSON.parse(val);
            const res = await adminFetch('/api/admin/sync-db', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify(parsed)
            });
            const data = await res.json();
            if (data.success) {
              showToast(`Đã đồng bộ thành công ${data.count} users!`, "success");
              document.getElementById('sync-json-input').value = '';
              fetchUsers();
            } else {
              showToast(data.detail || "Đồng bộ thất bại", "error");
            }
          } catch (e) {
            alert("Lỗi cú pháp JSON không hợp lệ: " + e.message);
          }
        }

        async function doCheckUser() {
          const target = document.getElementById('check-target').value.trim();
          const resBox = document.getElementById('check-result');
          if (!target) { alert("Vui lòng nhập Username, link Locket hoặc UID!"); return; }

          resBox.style.display = 'block';
          resBox.className = 'result-box';
          resBox.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang tra cứu trên máy chủ NoDNS và RevenueCat...';

          try {
            const res = await adminFetch('/api/admin/check-user', {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({ target: target })
            });
            const data = await res.json();

            if (data.success) {
              const u = data.user;
              resBox.className = 'result-box ' + (u.is_gold ? 'result-success' : 'result-error');
              resBox.innerHTML = `
                <div style="display:flex; align-items:center; gap:16px;">
                  <img src="${u.avatar || 'https://locket.cam/favicon.ico'}" style="width:52px; height:52px; border-radius:50%; border:2px solid var(--gold); object-fit:cover;">
                  <div>
                    <b style="font-size:16px; color:#fff;">@${u.username}</b>
                    <div style="font-size:13px; margin-top:4px;">
                      Trạng thái: <b>${u.is_gold ? '🟢 ĐANG CÓ GOLD' : '🔴 BẢN THƯỜNG (FREE)'}</b>
                      ${u.in_local_db ? '<span class="badge badge-active" style="margin-left:6px;"><i class="fa-solid fa-database"></i> Có trong Database NoDNS</span>' : '<span class="badge badge-pkg" style="margin-left:6px;">Chưa có trong Database NoDNS</span>'}
                    </div>
                    <div style="font-size:12px; color:var(--text-muted); margin-top:3px;">
                      UID: <code style="color:#ffd700;">${u.uid}</code> | Hạn dùng: <b>${u.expires_date || 'Không có'}</b>
                    </div>
                    ${u.local_user ? `<div style="font-size:12px; color:#a7f3d0; margin-top:2px;">Người tạo: <b>${u.local_user.created_by_name || 'Admin'}</b> (${u.local_user.package_name || 'Gói Vĩnh Viễn'})</div>` : ''}
                  </div>
                </div>
              `;
            } else {
              resBox.className = 'result-box result-error';
              resBox.innerHTML = `<i class="fa-solid fa-circle-xmark"></i> ${data.detail || data.error}`;
            }
          } catch (e) {
            resBox.className = 'result-box result-error';
            resBox.innerHTML = `<i class="fa-solid fa-circle-xmark"></i> Lỗi kết nối: ${e.message}`;
          }
        }

        async function loadWelcomeConfig() {
          try {
            const res = await adminFetch('/api/admin/config/welcome');
            const d = await res.json();
            if (d.success) {
              document.getElementById('welcome-tag-input').value = d.tag || '';
              document.getElementById('welcome-title-input').value = d.title || '';
              document.getElementById('welcome-body-input').value = d.body || '';
              document.getElementById('welcome-btn-input').value = d.button_title || '';
              const img = document.getElementById('welcome-preview-img');
              if (d.imageURL) {
                img.src = d.imageURL.replace('https://us-central1-locket-4252a.cloudfunctions.net', '');
              }
            }
          } catch (e) {}
        }

        async function saveWelcomeConfig() {
          const fd = new FormData();
          const f = document.getElementById('welcome-file-input').files[0];
          if (f) fd.append('file', f);
          fd.append('tag', document.getElementById('welcome-tag-input').value.trim());
          fd.append('title', document.getElementById('welcome-title-input').value.trim());
          fd.append('body', document.getElementById('welcome-body-input').value.trim());
          fd.append('button_title', document.getElementById('welcome-btn-input').value.trim());
          try {
            const res = await adminFetch('/api/admin/config/welcome', { method: 'POST', body: fd });
            const d = await res.json();
            if (d.success) {
              showToast(d.message, 'success');
              document.getElementById('welcome-file-input').value = '';
              loadWelcomeConfig();
            } else {
              showToast(d.detail || 'Lỗi cập nhật ảnh chào mừng', 'error');
            }
          } catch (e) { showToast('Lỗi: ' + e.message, 'error'); }
        }

        // Khởi động kiểm tra xác thực
        checkAuthAndInit();

        // =====================================================================
        // KIRA AI SETTINGS SCRIPT
        // =====================================================================
        async function loadKiraStatus() {
          try {
            const res = await adminFetch('/api/admin/config/kira');
            const data = await res.json();
            const badge = document.getElementById('kira-status-badge');
            const input = document.getElementById('kira-key-input');
            if (data.has_key) {
              if (badge) {
                badge.className = 'badge badge-success';
                badge.innerText = '🟢 Đã cấu hình Key (' + data.key_preview + ')';
              }
            } else {
              if (badge) {
                badge.className = 'badge badge-warning';
                badge.innerText = '🟡 PIL Fallback (Chưa nhập Key)';
              }
            }
          } catch(e) {}
        }

        async function saveKiraKey() {
          const key = document.getElementById('kira-key-input').value.trim();
          if (!key) {
            showToast('Vui lòng nhập Kira API Token!', 'error');
            return;
          }
          try {
            const res = await adminFetch('/api/admin/config/kira', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ kira_api_key: key, kira_enabled: true })
            });
            const d = await res.json();
            showToast(d.message || 'Đã lưu cấu hình Kira AI!', 'success');
            loadKiraStatus();
          } catch(e) {
            showToast('Lỗi lưu key: ' + e.message, 'error');
          }
        }

        async function testKiraConnection() {
          const msgBox = document.getElementById('kira-test-msg');
          if (!msgBox) return;
          msgBox.style.display = 'block';
          msgBox.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang kiểm tra kết nối Kira AI API (kira-2.5-image)...';
          const key = document.getElementById('kira-key-input').value.trim();
          try {
            const res = await adminFetch('/api/admin/test-kira', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ kira_api_key: key })
            });
            const d = await res.json();
            if (d.status === 'success') {
              msgBox.innerHTML = '<span style="color:#10b981;"><i class="fa-solid fa-circle-check"></i> ' + d.message + '</span>';
            } else {
              msgBox.innerHTML = '<span style="color:#ef4444;"><i class="fa-solid fa-circle-xmark"></i> ' + d.message + '</span>';
            }
          } catch(e) {
            msgBox.innerHTML = '<span style="color:#ef4444;"><i class="fa-solid fa-circle-xmark"></i> Lỗi: ' + e.message + '</span>';
          }
        }
      </script>
    </body>
    </html>
    """

# =====================================================================
# TRANSPARENT REVERSE PROXY & CATCH-ALL ROUTER CHO LOCKET CAMERA
# =====================================================================
def _sync_request_to_real_locket(method: str, target_url: str, headers: dict, body: bytes):
    import requests
    clean_headers = {k: v for k, v in headers.items() if k.lower() not in ("content-length", "transfer-encoding", "connection", "host", "accept-encoding")}
    clean_headers["Host"] = "api.locketcamera.com"
    return requests.request(
        method=method,
        url=target_url,
        headers=clean_headers,
        data=body,
        timeout=30,
        verify=False
    )

async def proxy_to_real_locket(request: Request, path: str):
    """Chuyển tiếp chuẩn xác các request thông thường của Locket (postMomentV2, friends,...) về máy chủ thật qua requests engine."""
    import asyncio
    target_host = "api.locketcamera.com"
    target_url = f"https://{target_host}/{path}"

    query_str = request.url.query
    if query_str:
        target_url += f"?{query_str}"

    headers = dict(request.headers)
    body = await request.body()
    if request.method.upper() == "POST" and body:
        try:
            b_json = json.loads(body.decode("utf-8", errors="ignore"))
            if isinstance(b_json, dict) and "data" not in b_json and not any(k in path.lower() for k in ["filter", "admin", "login", "auth", "token"]):
                body = json.dumps({"data": b_json}).encode("utf-8")
        except Exception:
            pass

    try:
        loop = asyncio.get_event_loop()
        resp = await loop.run_in_executor(None, _sync_request_to_real_locket, request.method, target_url, headers, body)
        print(f"🔀 [LOCKET PROXY SUCCESS] {request.method} /{path} -> HTTP {resp.status_code} ({len(resp.content)} bytes)")
        if "latest" in path.lower() or "moment" in path.lower():
            if resp.status_code == 400:
                print(f"⚠️ [400 DEBUG] Headers: {dict(headers)}")
                print(f"⚠️ [400 DEBUG] Body: {body[:500]}")
            print(f"📱 [MOMENT PROXY DEBUG] {path}: {resp.text[:500]}")
        resp_headers = {}
        for k, v in resp.headers.items():
            if k.lower() not in ("content-length", "transfer-encoding", "content-encoding", "connection"):
                resp_headers[k] = v

        raw_content = resp.content
        if raw_content and raw_content[:2] == bytes([0x1f, 0x8b]):
            import gzip
            try:
                raw_content = gzip.decompress(raw_content)
            except Exception as ge:
                print(f"⚠️ Lỗi giải nén gzip: {ge}")

        # Unblur & unlock Gold cho tat ca feed khoanh khac va ban be theo dinhtuan07
        try:
            if raw_content and (b"{" in raw_content or b"[" in raw_content):
                data = json.loads(raw_content.decode("utf-8", errors="ignore"))
                if isinstance(data, (dict, list)):
                    fetch_community_vip_users_sync()
                    auth_h = request.headers.get("authorization") or request.headers.get("Authorization") or ""
                    self_uid = extract_self_uid_from_auth_header(auth_h)
                    cip = request.client.host if request.client else ""
                    if not self_uid:
                        self_uid = CLIENT_IP_TO_UID.get(cip, "")
                    transform_locket_node(data, my_uid=self_uid, unlock_all_friends=False)
                    raw_content = json.dumps(data, ensure_ascii=False).encode("utf-8")
                    resp_headers["content-type"] = "application/json; charset=utf-8"
        except Exception:
            pass

        return BaseResponse(content=raw_content, status_code=resp.status_code, headers=resp_headers)
    except Exception as e:
        print(f"❌ [LOCKET PROXY ERROR] {request.method} /{path}: {e}")
        return JSONResponse({
            "result": {"status": "success", "success": True},
            "status": "success"
        })



_AUTO_EXPIRE_STARTED = False

@app.on_event("startup")
async def start_auto_expire_loop():
    global _AUTO_EXPIRE_STARTED
    if _AUTO_EXPIRE_STARTED:
        return
    _AUTO_EXPIRE_STARTED = True
    async def _loop():
        while True:
            try:
                expire_overdue_users()
            except Exception as e:
                print(f"⚠️ [AUTO EXPIRE LOOP ERR]: {e}")
            await asyncio.sleep(60)
    asyncio.create_task(_loop())

def run_servers():
    import threading
    server_key = os.path.join(CERT_DIR, "server.key")
    server_crt = os.path.join(CERT_DIR, "server.crt")
    port = int(os.environ.get("PORT", 8080))

    print("=" * 60)
    print("🚀 LOCKET GOLD NODNS SERVER ĐANG HOẠT ĐỘNG!")
    print(f"👉 Trang Quản trị Studio Admin: http://{SERVER_DOMAIN_OR_IP}:{port}/admin")
    print(f"👉 DoH Query Endpoint: https://{SERVER_DOMAIN_OR_IP}/dns-query")
    print("=" * 60)

    # 1. Chạy HTTPS trên Port 443 bằng SSL (nhận kết nối DoH và RevenueCat Spoof)
    def run_https():
        try:
            config_443 = uvicorn.Config(
                app,
                host="0.0.0.0",
                port=443,
                ssl_keyfile=server_key,
                ssl_certfile=server_crt,
                timeout_keep_alive=65,
                log_level="info"
            )
            server_443 = uvicorn.Server(config_443)
            server_443.run()
        except Exception as e:
            print("⚠️ Lỗi chạy cổng 443 HTTPS:", e)

    t = threading.Thread(target=run_https, daemon=True)
    t.start()

    # 2. Chạy HTTP trên Port 8080 (hoặc PORT)
    uvicorn.run(app, host="0.0.0.0", port=port, timeout_keep_alive=65, log_level="info")

if __name__ == "__main__":
    run_servers()