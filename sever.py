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
    u_name = u.get("display_name") or u.get("name") or uid[:8]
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
    html_path = os.path.join(BASE_DIR, "templates", "tai-dns.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    return HTMLResponse("<h1>Trang tải DNS chưa được tạo</h1>")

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
        "username": u.get("display_name") or u.get("name") or (resolved.get("username") if resolved else uid[:8]),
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
        "username": u.get("display_name") or u.get("name") or (resolved.get("username") if resolved else uid[:8]),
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
    html_path = os.path.join(BASE_DIR, "templates", "admin.html")
    if not os.path.exists(html_path):
        raise HTTPException(status_code=500, detail="templates/admin.html not found")
    with open(html_path, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())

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
# =====================================================================
# SHOP BÁN API KEY MOBILECONFIG — GỘP HOÀN CHỈNH VÀO SERVER
# Xác thực SePay bằng HMAC-SHA256 (Webhook Secret)
# =====================================================================
import secrets as _secrets
import hmac as _hmac

SHOP_KEYS_FILE = os.path.join(BASE_DIR, "shop_api_keys.json")

# ⚠️ CẤU HÌNH — ĐỔI THEO Ý BẠN
SHOP_SEPAY_WEBHOOK_SECRET = "whsec_LKGrV2QdodwNM8hN1dy4RuKlbERV6GrW"
SHOP_BANK_ID = "MBBANK"
SHOP_ACC_NO = "0888385536"
SHOP_ACC_NAME = "TỪ QUANG NAM"

SHOP_PRICES = {
    "free3d": 0,
    "1m": 20000,
    "1y": 49000,
    "lifetime": 69000,
}
SHOP_PACK_NAMES = {
    "free3d": "Free 3 ngày",
    "1m": "Gói 1 tháng",
    "1y": "Gói 1 năm",
    "lifetime": "Gói Vĩnh Viễn",
}

_SHOP_LOCK = threading.RLock()


def _shop_load() -> dict:
    with _SHOP_LOCK:
        if os.path.exists(SHOP_KEYS_FILE):
            try:
                with open(SHOP_KEYS_FILE, "r", encoding="utf-8") as f:
                    db = json.load(f)
                for k in ("keys", "orders", "free_used"):
                    db.setdefault(k, {})
                return db
            except Exception:
                pass
        return {"keys": {}, "orders": {}, "free_used": {}}


def _shop_save(db: dict):
    with _SHOP_LOCK:
        try:
            tmp = SHOP_KEYS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(db, f, ensure_ascii=False, indent=2)
            os.replace(tmp, SHOP_KEYS_FILE)
        except Exception as e:
            print(f"[SHOP] Lỗi lưu shop_api_keys.json: {e}")


def _shop_gen_key() -> str:
    h = _secrets.token_hex(6).upper()
    return f"LK-{h[0:4]}-{h[4:8]}-{h[8:12]}"


def _shop_gen_order_code() -> str:
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "LKG" + "".join(_secrets.choice(chars) for _ in range(13))


def _shop_calc_expiry(package: str) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    if package == "lifetime":
        return "9999-09-09T09:09:09Z"
    days = {"free3d": 3, "1m": 30, "1y": 365}.get(package, 30)
    return (now + datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----- Trang HTML shop -----
@app.get("/shop", response_class=HTMLResponse)
async def shop_page():
    return HTMLResponse(SHOP_HTML)


# ----- Tạo đơn hàng (gói trả phí) -----
@app.post("/api/shop/create-order")
async def shop_create_order(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    target = (body.get("target") or "").strip()
    package = (body.get("package") or "").strip()

    if not target:
        raise HTTPException(status_code=400, detail="Thiếu link/username Locket")
    if package not in SHOP_PRICES:
        raise HTTPException(status_code=400, detail="Gói không hợp lệ")
    if package == "free3d":
        raise HTTPException(status_code=400, detail="Gói free dùng /api/shop/claim-free")

    db = _shop_load()
    code = _shop_gen_order_code()
    while code in db["orders"]:
        code = _shop_gen_order_code()

    now = datetime.datetime.now(datetime.timezone.utc)
    db["orders"][code] = {
        "target": target,
        "package": package,
        "amount": SHOP_PRICES[package],
        "status": "pending",
        "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": (now + datetime.timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _shop_save(db)

    return {
        "success": True,
        "code": code,
        "amount": SHOP_PRICES[package],
        "package": package,
        "package_name": SHOP_PACK_NAMES[package],
    }


# ----- Gói free: tạo key ngay -----
@app.post("/api/shop/claim-free")
async def shop_claim_free(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    target = (body.get("target") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Thiếu link/username Locket")

    resolved = resolve_locket_user(target)
    norm = ((resolved.get("uid") if resolved else None) or target).strip()

    db = _shop_load()
    if norm in db["free_used"]:
        raise HTTPException(status_code=429, detail="Tài khoản này đã dùng gói free 3 ngày rồi. Vui lòng mua gói khác.")

    api_key = _shop_gen_key()
    while api_key in db["keys"]:
        api_key = _shop_gen_key()

    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db["keys"][api_key] = {
        "target": target,
        "package": "free3d",
        "status": "active",
        "created_at": now_str,
        "expires_at": _shop_calc_expiry("free3d"),
    }
    db["free_used"][norm] = now_str
    _shop_save(db)

    return {"success": True, "api_key": api_key, "package": "free3d"}


# ----- Poll kiểm tra thanh toán -----
@app.get("/api/shop/check-payment")
async def shop_check_payment(code: str = ""):
    if not code:
        raise HTTPException(status_code=400, detail="Thiếu code")
    db = _shop_load()
    order = db["orders"].get(code)
    if not order or order.get("status") != "paid":
        return {"paid": False}
    return {
        "paid": True,
        "api_key": order.get("api_key", ""),
        "package": order.get("package"),
        "package_name": SHOP_PACK_NAMES.get(order.get("package"), ""),
    }


# ----- Webhook SePay (xác thực HMAC-SHA256) -----
@app.post("/api/shop/webhook-sepay")
async def shop_webhook_sepay(request: Request):
    raw_body = await request.body()
    timestamp = request.headers.get("x-sepay-timestamp", "")
    signature = request.headers.get("x-sepay-signature", "")

    if not timestamp or not signature:
        raise HTTPException(status_code=401, detail="Thiếu signature headers")

    try:
        ts_int = int(timestamp)
    except ValueError:
        raise HTTPException(status_code=401, detail="Timestamp không hợp lệ")

    if abs(int(time.time()) - ts_int) > 300:
        raise HTTPException(status_code=401, detail="Request đã hết hạn")

    msg = f"{timestamp}.".encode() + raw_body
    expected = "sha256=" + _hmac.new(
        SHOP_SEPAY_WEBHOOK_SECRET.encode(), msg, hashlib.sha256
    ).hexdigest()

    if not _hmac.compare_digest(expected, signature):
        print(f"[SHOP WEBHOOK] ❌ Signature sai. Nhận: {signature[:20]}... Mong đợi: {expected[:20]}...")
        raise HTTPException(status_code=401, detail="Signature không hợp lệ")

    try:
        payload = json.loads(raw_body)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    if payload.get("transferType") and payload["transferType"] != "in":
        return {"success": True, "ignored": "outgoing"}

    code = (payload.get("code") or "").strip()
    amount = int(payload.get("transferAmount") or 0)
    if not code:
        return {"success": True, "ignored": "no_code"}

    db = _shop_load()
    order = db["orders"].get(code)
    if not order:
        print(f"[SHOP WEBHOOK] ⚠️ Không tìm thấy order {code}")
        return {"success": True, "ignored": "unknown_order"}

    if amount < order["amount"]:
        print(f"[SHOP WEBHOOK] ⚠️ Sai số tiền: {amount} < {order['amount']}")
        return {"success": True, "ignored": "wrong_amount"}

    if order.get("status") == "paid":
        return {"success": True, "ignored": "already_paid"}

    # ✅ Tự động tạo key
    api_key = _shop_gen_key()
    while api_key in db["keys"]:
        api_key = _shop_gen_key()

    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db["keys"][api_key] = {
        "target": order["target"],
        "package": order["package"],
        "status": "active",
        "created_at": now_str,
        "expires_at": _shop_calc_expiry(order["package"]),
    }
    order["status"] = "paid"
    order["paid_at"] = now_str
    order["api_key"] = api_key
    order["sepay_amount"] = amount
    _shop_save(db)

    print(f"[SHOP WEBHOOK] ✅ TỰ ĐỘNG DUYỆT: {code} -> key {api_key} ({order['package']})")
    return {"success": True}


# ----- Đổi key -> tải mobileconfig -----
@app.post("/api/shop/claim")
async def shop_claim(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    api_key = (body.get("api_key") or "").strip().upper()
    if not api_key:
        raise HTTPException(status_code=400, detail="Thiếu api_key")

    db = _shop_load()
    k = db["keys"].get(api_key)
    if not k:
        raise HTTPException(status_code=404, detail="API key không tồn tại")

    if k.get("status") != "active":
        raise HTTPException(status_code=403, detail="API key đã bị khóa")

    exp_dt = parse_datetime_safe(k.get("expires_at", ""))
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if exp_dt and now_utc > exp_dt:
        k["status"] = "expired"
        _shop_save(db)
        raise HTTPException(status_code=403, detail="API key đã hết hạn")

    resolved = resolve_locket_user(k["target"])
    if not resolved or not resolved.get("uid"):
        raise HTTPException(status_code=400, detail="Không tìm thấy tài khoản Locket")

    uid = resolved["uid"]
    ok, msg = alias_subscriber_revenuecat(
        "internal_mock_source", uid,
        package_code=k["package"], note="Mua qua shop API key"
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)

    u = load_users_db()["users"][uid]
    return {
        "success": True,
        "api_key": api_key,
        "username": resolved.get("username") or uid,
        "package": k["package"],
        "package_name": SHOP_PACK_NAMES.get(k["package"], ""),
        "expires_at": u["expires_at"],
        "download_url": f"/api/gold/download-dns?uid={uid}&token={u['dns_token']}",
    }


# ----- Admin xem danh sách key -----
@app.get("/api/admin/shop/keys")
async def admin_shop_keys(request: Request):
    if not is_admin_authenticated(request):
        raise HTTPException(status_code=401, detail="Unauthorized")
    db = _shop_load()
    return {
        "total_keys": len(db.get("keys", {})),
        "total_orders": len(db.get("orders", {})),
        "keys": db.get("keys", {}),
        "orders": db.get("orders", {}),
    }


# ----- Admin thu hồi key -----
@app.post("/api/admin/shop/revoke")
async def admin_shop_revoke(request: Request):
    if not is_admin_authenticated(request):
        raise HTTPException(status_code=401, detail="Unauthorized")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    api_key = (body.get("api_key") or "").strip().upper()
    if not api_key:
        raise HTTPException(status_code=400, detail="Thiếu api_key")
    db = _shop_load()
    if api_key not in db["keys"]:
        raise HTTPException(status_code=404, detail="Key không tồn tại")
    db["keys"][api_key]["status"] = "revoked"
    _shop_save(db)
    return {"success": True}


SHOP_HTML = """<!DOCTYPE html>
<html lang="vi"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Locket Gold — Mua API Key</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,sans-serif;max-width:520px;margin:0 auto;padding:20px;background:#0f172a;color:#fff;min-height:100vh}
h1{text-align:center;font-size:24px;margin-bottom:20px}
h3{font-size:17px;margin-bottom:14px}
.card{background:#1e293b;border-radius:16px;padding:20px;margin-bottom:16px;border:1px solid #334155}
.pkg{display:flex;justify-content:space-between;align-items:center;padding:14px 16px;border:2px solid #334155;border-radius:12px;margin-bottom:10px;cursor:pointer;transition:.15s}
.pkg:hover{border-color:#64748b}
.pkg.active{border-color:#fbbf24;background:#292524}
.pkg b{font-size:16px;display:block}
.pkg small{font-size:12px;color:#94a3b8;display:block;margin-top:2px}
.pkg .price{color:#fbbf24;font-weight:700;font-size:17px;white-space:nowrap}
input{width:100%;padding:13px 14px;border-radius:10px;border:1px solid #475569;background:#0f172a;color:#fff;font-size:15px;margin-bottom:12px;font-family:inherit}
input:focus{outline:none;border-color:#fbbf24}
button{width:100%;padding:14px;border:none;border-radius:10px;background:#fbbf24;color:#000;font-weight:700;font-size:16px;cursor:pointer;font-family:inherit;transition:.15s}
button:hover:not(:disabled){background:#fcd34d}
button:disabled{opacity:.5;cursor:not-allowed}
.qr{text-align:center;margin:16px 0}
.qr img{width:240px;max-width:100%;border-radius:12px;background:#fff;padding:10px}
.key{background:#000;color:#fbbf24;padding:16px;border-radius:10px;font-family:'Courier New',monospace;font-size:19px;text-align:center;letter-spacing:2px;margin:12px 0;word-break:break-all;font-weight:700}
.order-code{background:#334155;color:#fbbf24;padding:12px;border-radius:10px;font-family:monospace;font-size:16px;text-align:center;letter-spacing:1px;margin:10px 0}
.msg{padding:12px;border-radius:10px;margin-top:12px;font-size:14px;line-height:1.5}
.msg.err{background:#7f1d1d;color:#fecaca}
.msg.ok{background:#14532d;color:#bbf7d0}
.hidden{display:none!important}
.muted{color:#94a3b8;font-size:13px;line-height:1.6}
.divider{height:1px;background:#334155;margin:20px 0}
.status-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#fbbf24;margin-right:6px;animation:pulse 1.5s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
</style></head><body>
<h1>💛 Locket Gold</h1>

<div id="step1" class="card">
<h3>1. Chọn gói</h3>
<div class="pkg" data-pkg="free3d"><div><b>Free 3 ngày</b><small>Dùng thử miễn phí</small></div><span class="price">0đ</span></div>
<div class="pkg" data-pkg="1m"><div><b>Gói 1 tháng</b><small>30 ngày</small></div><span class="price">20.000đ</span></div>
<div class="pkg" data-pkg="1y"><div><b>Gói 1 năm</b><small>365 ngày</small></div><span class="price">49.000đ</span></div>
<div class="pkg" data-pkg="lifetime"><div><b>Gói Vĩnh Viễn</b><small>Mãi mãi</small></div><span class="price">69.000đ</span></div>
<div class="divider"></div>
<h3>2. Nhập link Locket</h3>
<input id="target" placeholder="https://locket.cam/... hoặc @username">
<button id="btnOrder" onclick="createOrder()">Tạo đơn hàng</button>
<div id="msg1" class="msg hidden"></div>
</div>

<div id="step2" class="card hidden">
<h3>Quét QR để thanh toán</h3>
<p class="muted" id="payFor"></p>
<div class="qr"><img id="qrImg" alt="QR"></div>
<p class="muted" style="text-align:center;margin-bottom:6px">Nội dung chuyển khoản:</p>
<div class="order-code" id="orderCode">—</div>
<p class="muted" style="margin-top:12px">Đơn tự hủy sau 15 phút. Hệ thống tự kiểm tra mỗi 5 giây.</p>
<p id="status" style="text-align:center;color:#fbbf24;margin-top:12px;font-weight:600">
<span class="status-dot"></span>Đang chờ thanh toán...
</p>
</div>

<div id="step3" class="card hidden">
<h3>✅ Thanh toán thành công!</h3>
<p class="muted">API Key của bạn (lưu lại ngay):</p>
<div id="apiKey" class="key">—</div>
<button onclick="copyKey()">📋 Sao chép key</button>
<div class="divider"></div>
<h3>3. Tải file cấu hình DNS</h3>
<input id="claimKey" placeholder="Dán API key">
<button onclick="claim()">📥 Tải file cấu hình</button>
<div id="msg3" class="msg hidden"></div>
<div class="divider"></div>
<h3>📌 Hướng dẫn iPhone</h3>
<ol class="muted" style="padding-left:20px;line-height:1.9">
<li>Tải file .mobileconfig (bấm Cho phép)</li>
<li>Cài đặt iPhone → Đã tải về hồ sơ → Cài đặt</li>
<li>Cài đặt chung → Giới thiệu → Cài đặt tin cậy chứng nhận → BẬT Locket Gold CA</li>
<li>Mở lại Locket → tận hưởng Gold!</li>
</ol>
</div>

<script>
let selectedPkg=null,currentOrder=null,pollTimer=null;
document.querySelectorAll('.pkg').forEach(el=>{
  el.onclick=()=>{
    document.querySelectorAll('.pkg').forEach(x=>x.classList.remove('active'));
    el.classList.add('active');selectedPkg=el.dataset.pkg;
  };
});
async function createOrder(){
  const msg=document.getElementById('msg1');msg.classList.add('hidden');
  const target=document.getElementById('target').value.trim();
  if(!selectedPkg)return showMsg(msg,'⚠ Chọn gói','err');
  if(!target)return showMsg(msg,'⚠ Nhập link Locket','err');
  if(selectedPkg==='free3d'){
    const btn=document.getElementById('btnOrder');btn.disabled=true;btn.textContent='Đang tạo...';
    try{
      const r=await fetch('/api/shop/claim-free',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target})});
      const d=await r.json();
      if(!r.ok)throw new Error(d.detail||'Lỗi');
      showStep3(d.api_key);
    }catch(e){showMsg(msg,'❌ '+e.message,'err');}
    finally{btn.disabled=false;btn.textContent='Tạo đơn hàng';}
    return;
  }
  const btn=document.getElementById('btnOrder');btn.disabled=true;btn.textContent='Đang tạo...';
  try{
    const r=await fetch('/api/shop/create-order',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target,package:selectedPkg})});
    const d=await r.json();
    if(!r.ok)throw new Error(d.detail||'Lỗi');
    currentOrder={code:d.code,amount:d.amount,package:d.package};
    document.getElementById('step1').classList.add('hidden');
    document.getElementById('step2').classList.remove('hidden');
    document.getElementById('payFor').textContent=d.package_name+' — '+d.amount.toLocaleString('vi-VN')+'đ';
    document.getElementById('orderCode').textContent=d.code;
    document.getElementById('qrImg').src='https://img.vietqr.io/image/MBBANK-0888385536-compact.png?amount='+d.amount+'&addInfo='+encodeURIComponent(d.code)+'&accountName='+encodeURIComponent('TỪ QUANG NAM');
    poll();
  }catch(e){showMsg(msg,'❌ '+e.message,'err');}
  finally{btn.disabled=false;btn.textContent='Tạo đơn hàng';}
}
function poll(){
  if(!currentOrder)return;
  fetch('/api/shop/check-payment?code='+encodeURIComponent(currentOrder.code))
    .then(r=>r.json()).then(d=>{
      if(d.paid&&d.api_key){clearTimeout(pollTimer);currentOrder=null;
        document.getElementById('step2').classList.add('hidden');showStep3(d.api_key);
      }else{pollTimer=setTimeout(poll,5000);}
    }).catch(()=>{pollTimer=setTimeout(poll,5000);});
}
function showStep3(k){
  document.getElementById('step3').classList.remove('hidden');
  document.getElementById('apiKey').textContent=k;
  document.getElementById('claimKey').value=k;
  window.scrollTo({top:0,behavior:'smooth'});
}
function copyKey(){
  const k=document.getElementById('apiKey').textContent;
  navigator.clipboard.writeText(k).then(()=>alert('Đã sao chép!')).catch(()=>alert('Chép thủ công: '+k));
}
async function claim(){
  const msg=document.getElementById('msg3');msg.className='msg';msg.classList.remove('hidden');msg.textContent='⏳ Đang xử lý...';
  const api_key=document.getElementById('claimKey').value.trim();
  if(!api_key){msg.className='msg err';msg.textContent='⚠ Nhập key';return;}
  try{
    const r=await fetch('/api/shop/claim',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({api_key})});
    const d=await r.json();
    if(!r.ok)throw new Error(d.detail||'Lỗi');
    msg.className='msg ok';msg.textContent='✅ Đang tải file...';
    window.location.href=d.download_url;
  }catch(e){msg.className='msg err';msg.textContent='❌ '+e.message;}
}
function showMsg(el,t,c){el.textContent=t;el.className='msg '+c;el.classList.remove('hidden');}
</script></body></html>"""
# =====================================================================
# END SHOP
# =====================================================================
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


# =====================================================================
# PHẦN CTV — CƠ CHẾ SỐ LẦN KÍCH HOẠT (USES)
# =====================================================================

def _get_ctv_from_request(request: Request) -> dict | None:
    """Lấy thông tin CTV từ token trong cookie hoặc header."""
    token = request.cookies.get("ctv_token") or \
            request.headers.get("x-ctv-token") or ""
    if not token:
        return None
    db = load_ctv_db()
    for ctv in db.get("ctvs", {}).values():
        if ctv.get("status") == "active" and token == f"ctv_{ctv['id']}_secret":
            return ctv
    return None


def _ctv_uses(ctv: dict) -> int:
    """Đọc số lần còn lại (tương thích DB cũ dùng points)."""
    return int(ctv.get("uses", ctv.get("points", 0)))


@app.post("/api/ctv/login")
async def ctv_login(request: Request, response: Response):
    """Đăng nhập CTV bằng id + password."""
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = (body.get("password") or "").strip()
    db = load_ctv_db()
    for ctv in db.get("ctvs", {}).values():
        if ctv.get("id") == username and ctv.get("password") == password \
           and ctv.get("status") == "active":
            token = f"ctv_{ctv['id']}_secret"
            response.set_cookie("ctv_token", token, max_age=7*86400,
                                httponly=False, samesite="lax", path="/")
            return {
                "success": True,
                "token": token,
                "name": ctv["name"],
                "uses": _ctv_uses(ctv),
            }
    return JSONResponse(
        status_code=401,
        content={"success": False, "error": "Sai tài khoản/mật khẩu"}
    )


@app.get("/api/ctv/me")
async def ctv_me(request: Request):
    """Lấy thông tin CTV đang đăng nhập."""
    ctv = _get_ctv_from_request(request)
    if not ctv:
        return JSONResponse(status_code=401, content={"error": "Chưa đăng nhập"})
    return {
        "id": ctv["id"],
        "name": ctv["name"],
        "uses": _ctv_uses(ctv),
    }


@app.get("/api/ctv/customers")
async def ctv_customers(request: Request):
    """Danh sách khách do CTV này tạo."""
    ctv = _get_ctv_from_request(request)
    if not ctv:
        raise HTTPException(401, "Chưa đăng nhập")
    db = load_users_db()
    mine = {}
    for uid, u in db.get("users", {}).items():
        if str(u.get("created_by", "")) == ctv["id"]:
            mine[uid] = {
                **u,
                # Ưu tiên display_name (chuỗi CTV gõ) → name → uid
                "display_name": u.get("display_name") or u.get("name") or uid,
            }
    return {"customers": mine, "count": len(mine)}


@app.post("/api/ctv/upgrade-gold")
async def ctv_upgrade_gold(request: Request):
    """CTV kích hoạt Gold cho khách — mỗi lần trừ 1 lượt (uses)."""
    ctv = _get_ctv_from_request(request)
    if not ctv:
        raise HTTPException(401, "Chưa đăng nhập")

    body = await request.json()
    target = (body.get("target") or "").strip()
    package_code = body.get("package", "lifetime")
    custom_days = body.get("days")
    note = (body.get("note") or "").strip()

    if not target:
        raise HTTPException(400, "Nhập link Locket / username / UID")

    # ===== KIỂM TRA SỐ LẦN =====
    uses_left = _ctv_uses(ctv)
    if uses_left <= 0:
        raise HTTPException(
            400,
            "Đã hết lượt kích hoạt. Vui lòng liên hệ Admin để được cấp thêm."
        )

    resolved = resolve_locket_user(target)
    if not resolved:
        raise HTTPException(400, "Không tìm thấy tài khoản Locket")

    # Kích hoạt (dùng lại engine có sẵn)
    ok, msg = alias_subscriber_revenuecat(
        "internal_mock_source", resolved["uid"],
        package_code=package_code, custom_days=custom_days, note=note
    )
    if not ok:
        raise HTTPException(400, msg)

    # Gán created_by + lưu display_name + trừ 1 lượt
    display_name = target  # giữ nguyên chuỗi CTV gõ (@username / link / UID)
    with _USERS_DB_LOCK:
        udb = load_users_db()
        udb["users"][resolved["uid"]]["created_by"] = ctv["id"]
        udb["users"][resolved["uid"]]["created_by_name"] = ctv["name"]
        udb["users"][resolved["uid"]]["display_name"] = display_name
        save_users_db(udb)

        cdb = load_ctv_db()
        cdb["ctvs"][ctv["id"]]["uses"] = uses_left - 1
        # Dọn field cũ nếu còn
        cdb["ctvs"][ctv["id"]].pop("points", None)
        save_ctv_db(cdb)

    u = load_users_db()["users"][resolved["uid"]]
    return {
        "success": True,
        "uid": resolved["uid"],
        "username": display_name,
        "package_name": u["package_name"],
        "expires_at": u["expires_at"],
        "uses_left": cdb["ctvs"][ctv["id"]]["uses"],
        "download_url": f"/api/ctv/download-dns?uid={resolved['uid']}",
    }


@app.get("/api/ctv/download-dns")
async def ctv_download_dns(uid: str, request: Request):
    """Tải file .mobileconfig cho khách — chỉ khách của CTV này."""
    ctv = _get_ctv_from_request(request)
    if not ctv:
        raise HTTPException(401, "Chưa đăng nhập")
    db = load_users_db()
    u = db["users"].get(uid)
    if not u or str(u.get("created_by")) != ctv["id"]:
        raise HTTPException(403, "Không phải khách của bạn")
    if not u.get("dns_token"):
        u["dns_token"] = uuid.uuid4().hex[:16]
        save_users_db(db)
    return _build_user_mobileconfig_response(uid, u)


@app.get("/ctv", response_class=HTMLResponse)
async def ctv_page():
    """Trang HTML cho CTV."""
    p = os.path.join(BASE_DIR, "templates", "ctv.html")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    return HTMLResponse("<h1>templates/ctv.html chưa có</h1>")

# =====================================================================
# ADMIN QUẢN LÝ CTV
# =====================================================================

def _require_admin(request: Request):
    """Kiểm tra token admin. Tái sử dụng logic auth hiện có nếu có."""
    # Nếu sever.py đã có hàm check admin → gọi lại hàm đó
    # Ví dụ: if not is_admin(request): raise HTTPException(401, "Chưa đăng nhập admin")
    # Dưới đây là fallback đơn giản dựa trên cookie/header
    token = request.cookies.get("admin_token") or \
            request.headers.get("x-admin-token") or ""
    if not token:
        raise HTTPException(401, "Chưa đăng nhập admin")
    # Nếu có ADMIN_TOKEN cố định trong config:
    # if token != ADMIN_TOKEN: raise HTTPException(401, "Token sai")
    return True


@app.get("/api/admin/ctv/list")
async def admin_ctv_list(request: Request):
    """Danh sách tất cả CTV + thống kê."""
    _require_admin(request)
    cdb = load_ctv_db()
    udb = load_users_db()

    ctvs = cdb.get("ctvs", {})
    users = udb.get("users", {})

    # Đếm khách theo từng CTV
    count_by_ctv = {}
    for u in users.values():
        cid = str(u.get("created_by", ""))
        if cid:
            count_by_ctv[cid] = count_by_ctv.get(cid, 0) + 1

    result = []
    for cid, c in ctvs.items():
        result.append({
            "id": cid,
            "name": c.get("name", ""),
            "status": c.get("status", "inactive"),
            "uses": int(c.get("uses", c.get("points", 0))),
            "created_at": c.get("created_at", ""),
            "customer_count": count_by_ctv.get(cid, 0),
        })

    # Thống kê tổng
    total_uses = sum(r["uses"] for r in result)
    total_customers = sum(r["customer_count"] for r in result)
    active_count = sum(1 for r in result if r["status"] == "active")

    return {
        "ctvs": result,
        "stats": {
            "total_ctv": len(result),
            "active_ctv": active_count,
            "total_uses": total_uses,
            "total_customers": total_customers,
        }
    }


@app.post("/api/admin/ctv/add")
async def admin_ctv_add(request: Request):
    """Thêm CTV mới."""
    _require_admin(request)
    body = await request.json()

    cid = (body.get("id") or "").strip()
    name = (body.get("name") or "").strip()
    password = (body.get("password") or "").strip()
    uses = int(body.get("uses", 0))

    if not cid or not name or not password:
        raise HTTPException(400, "Thiếu id / tên / mật khẩu")
    if uses < 0:
        raise HTTPException(400, "Số lần không hợp lệ")

    with _USERS_DB_LOCK:
        cdb = load_ctv_db()
        if cid in cdb.get("ctvs", {}):
            raise HTTPException(400, f"CTV '{cid}' đã tồn tại")
        cdb.setdefault("ctvs", {})[cid] = {
            "id": cid,
            "name": name,
            "password": password,
            "status": "active",
            "uses": uses,
            "created_at": datetime.utcnow().isoformat() + "Z",
        }
        save_ctv_db(cdb)

    return {"success": True, "id": cid}


@app.post("/api/admin/ctv/update")
async def admin_ctv_update(request: Request):
    """Sửa tên / mật khẩu / trạng thái / số lần của CTV."""
    _require_admin(request)
    body = await request.json()

    cid = (body.get("id") or "").strip()
    if not cid:
        raise HTTPException(400, "Thiếu id CTV")

    with _USERS_DB_LOCK:
        cdb = load_ctv_db()
        ctv = cdb.get("ctvs", {}).get(cid)
        if not ctv:
            raise HTTPException(404, f"Không tìm thấy CTV '{cid}'")

        if "name" in body and body["name"]:
            ctv["name"] = body["name"].strip()
        if "password" in body and body["password"]:
            ctv["password"] = body["password"].strip()
        if "status" in body and body["status"] in ("active", "inactive", "locked"):
            ctv["status"] = body["status"]
        if "uses" in body:
            try:
                new_uses = int(body["uses"])
                if new_uses < 0:
                    raise ValueError
                ctv["uses"] = new_uses
            except (ValueError, TypeError):
                raise HTTPException(400, "Số lần không hợp lệ")

        save_ctv_db(cdb)

    return {"success": True, "id": cid}


@app.post("/api/admin/ctv/add-uses")
async def admin_ctv_add_uses(request: Request):
    """Cấp thêm lượt cho CTV (cộng dồn)."""
    _require_admin(request)
    body = await request.json()

    cid = (body.get("id") or "").strip()
    amount = int(body.get("amount", 0))
    if not cid:
        raise HTTPException(400, "Thiếu id CTV")
    if amount <= 0:
        raise HTTPException(400, "Số lượt cấp thêm phải > 0")

    with _USERS_DB_LOCK:
        cdb = load_ctv_db()
        ctv = cdb.get("ctvs", {}).get(cid)
        if not ctv:
            raise HTTPException(404, f"Không tìm thấy CTV '{cid}'")
        cur = int(ctv.get("uses", ctv.get("points", 0)))
        ctv["uses"] = cur + amount
        ctv.pop("points", None)
        save_ctv_db(cdb)

    return {"success": True, "id": cid, "uses": ctv["uses"]}


@app.post("/api/admin/ctv/delete")
async def admin_ctv_delete(request: Request):
    """Xoá CTV."""
    _require_admin(request)
    body = await request.json()

    cid = (body.get("id") or "").strip()
    if not cid:
        raise HTTPException(400, "Thiếu id CTV")

    with _USERS_DB_LOCK:
        cdb = load_ctv_db()
        if cid not in cdb.get("ctvs", {}):
            raise HTTPException(404, f"Không tìm thấy CTV '{cid}'")
        del cdb["ctvs"][cid]
        save_ctv_db(cdb)

    return {"success": True, "id": cid}


@app.get("/api/admin/ctv/{cid}/customers")
async def admin_ctv_customers(cid: str, request: Request):
    """Danh sách khách của 1 CTV."""
    _require_admin(request)
    udb = load_users_db()
    mine = {}
    for uid, u in udb.get("users", {}).items():
        if str(u.get("created_by", "")) == cid:
            mine[uid] = {
                **u,
                "display_name": u.get("display_name") or u.get("name") or uid,
            }
    return {"customers": mine, "count": len(mine)}


@app.get("/admin/ctv", response_class=HTMLResponse)
async def admin_ctv_page():
    """Trang quản lý CTV cho admin."""
    p = os.path.join(BASE_DIR, "templates", "admin_ctv.html")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    return HTMLResponse("<h1>templates/admin_ctv.html chưa có</h1>")
    
if __name__ == "__main__":
    run_servers()