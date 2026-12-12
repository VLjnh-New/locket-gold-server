"""
Kira Token Manager & Auto-Rotation Engine (kira-2.5-image)
Dành riêng cho Locket Server & Telegram Admin Bot

Tính năng:
- Lưu trữ danh sách token Kira AI trong file kira_tokens.json
- Tự động luân chuyển token khi token hiện tại hết lượt dùng (401, 402, 403, 429, insufficient quota...)
- Tự động XÓA VĨNH VIỄN token đã hết hạn khỏi danh sách
- Hỗ trợ nạp 1 hoặc hàng loạt token cùng lúc qua bot Telegram (/token)
- Tự động gửi thông báo Telegram cho Admin khi token hết lượt và chuyển sang token mới
- Tự động retry tạo ảnh AI ngay lập tức với token mới để người dùng Locket không bị lỗi
- Kiểm tra tính hợp lệ của token trực tiếp với Kira AI API (model kira-2.5-image)
"""

from __future__ import annotations
import os
import re
import json
import time
import datetime
import logging
import tempfile
import threading
from typing import Optional, List, Dict, Any, Tuple
import requests

logger = logging.getLogger("kira_token_mgr")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KIRA_TOKENS_FILE = os.path.join(BASE_DIR, "kira_tokens.json")
USERS_DB_FILE = os.path.join(BASE_DIR, "users_db.json")

# Telegram Bot Config để gửi thông báo khẩn cấp tới Admin
BOT_TOKEN = "8774816426:AAF_sYmGKPTEAtYNMu5ztxaZlzj6zEbMsTc"
DEFAULT_ADMIN_IDS = [6594643149]

KIRA_BASE_URL = "https://kiraai.vn/api/v1"
KIRA_IMAGE_MODEL = "kira-2.5-image"
DEFAULT_FALLBACK_TOKEN = "kira_2767a27dab960e436a8c8e7b5de8c1c6"

_file_lock = threading.Lock()


def _get_admin_ids() -> List[int]:
    """Lấy danh sách Admin Telegram từ users_db hoặc ctv_db"""
    try:
        if os.path.exists(USERS_DB_FILE):
            with open(USERS_DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                admins = data.get("admin_ids") or data.get("config", {}).get("admin_ids")
                if admins and isinstance(admins, list):
                    return [int(a) for a in admins]
    except Exception:
        pass
    return DEFAULT_ADMIN_IDS


def notify_admin_telegram(message_html: str):
    """Gửi tin nhắn thông báo HTML tới tất cả Admin Telegram"""
    def _send():
        admin_ids = _get_admin_ids()
        for aid in admin_ids:
            try:
                requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                    json={
                        "chat_id": aid,
                        "text": message_html,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True
                    },
                    timeout=8.0
                )
            except Exception as e:
                logger.warning(f"Lỗi gửi thông báo Telegram tới {aid}: {e}")

    threading.Thread(target=_send, daemon=True).start()


class KiraTokenManager:
    def __init__(self, filepath: str = KIRA_TOKENS_FILE):
        self.filepath = filepath
        self._ensure_init()

    def _ensure_init(self):
        """Khởi tạo file kira_tokens.json nếu chưa tồn tại"""
        with _file_lock:
            if not os.path.exists(self.filepath):
                init_token = DEFAULT_FALLBACK_TOKEN
                if os.path.exists(USERS_DB_FILE):
                    try:
                        with open(USERS_DB_FILE, "r", encoding="utf-8") as f:
                            udata = json.load(f)
                            cfg_token = udata.get("config", {}).get("kira_api_key")
                            if cfg_token and cfg_token.strip():
                                init_token = cfg_token.strip()
                    except Exception:
                        pass

                data = {
                    "model": KIRA_IMAGE_MODEL,
                    "active_token": init_token,
                    "tokens": [init_token] if init_token else [],
                    "exhausted_tokens": [],
                    "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                }
                with open(self.filepath, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)

    def load_data(self) -> Dict[str, Any]:
        """Tải dữ liệu token từ disk"""
        with _file_lock:
            if not os.path.exists(self.filepath):
                self._ensure_init()
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                logger.error(f"Lỗi đọc {self.filepath}: {e}")
                data = {
                    "model": KIRA_IMAGE_MODEL,
                    "active_token": DEFAULT_FALLBACK_TOKEN,
                    "tokens": [DEFAULT_FALLBACK_TOKEN],
                    "exhausted_tokens": []
                }
            return data

    def save_data(self, data: Dict[str, Any]):
        """Lưu dữ liệu token xuống disk và đồng bộ sang users_db"""
        with _file_lock:
            data["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            try:
                with open(self.filepath, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.error(f"Lỗi ghi {self.filepath}: {e}")

        # Đồng bộ sang users_db.json bằng atomic replace để không làm hỏng/trắng file
        tmp_users_path = None
        try:
            with _file_lock:
                if os.path.exists(USERS_DB_FILE):
                    with open(USERS_DB_FILE, "r", encoding="utf-8") as f:
                        udata = json.load(f)
                    if isinstance(udata, dict):
                        cfg = udata.setdefault("config", {})
                        cfg["kira_api_key"] = data.get("active_token", "")
                        cfg["kira_tokens"] = data.get("tokens", [])
                        db_dir = os.path.dirname(USERS_DB_FILE) or BASE_DIR
                        with tempfile.NamedTemporaryFile(
                            mode="w",
                            encoding="utf-8",
                            dir=db_dir,
                            prefix=".users_db_kira_",
                            suffix=".tmp",
                            delete=False
                        ) as tf:
                            tmp_users_path = tf.name
                            json.dump(udata, tf, ensure_ascii=False, indent=2)
                            tf.flush()
                            os.fsync(tf.fileno())
                        os.replace(tmp_users_path, USERS_DB_FILE)
        except Exception:
            if tmp_users_path and os.path.exists(tmp_users_path):
                try:
                    os.remove(tmp_users_path)
                except Exception:
                    pass

    def get_active_token(self) -> str:
        """Lấy token Kira AI đang hoạt động"""
        data = self.load_data()
        tokens = data.get("tokens", [])
        active = data.get("active_token", "")

        if not active or active not in tokens:
            if tokens:
                active = tokens[0]
                data["active_token"] = active
                self.save_data(data)
            else:
                active = ""
        return active

    def get_all_tokens(self) -> List[str]:
        """Lấy danh sách toàn bộ token còn trong kho"""
        data = self.load_data()
        return data.get("tokens", [])

    def add_tokens(self, raw_input: str | List[str]) -> Tuple[int, List[str]]:
        """
        Thêm một hoặc nhiều token vào kho.
        Tự động parse các token bắt đầu bằng kira_ hoặc các chuỗi token hợp lệ.
        """
        if isinstance(raw_input, str):
            found = re.findall(r"kira_[a-zA-Z0-9_\-]+", raw_input)
            if not found:
                candidates = re.split(r"[\s,\n\r]+", raw_input.strip())
                found = [c.strip() for c in candidates if len(c.strip()) >= 15]
        else:
            found = [str(t).strip() for t in raw_input if len(str(t).strip()) >= 15]

        data = self.load_data()
        current_tokens = data.get("tokens", [])
        added = []

        for t in found:
            if t not in current_tokens:
                current_tokens.append(t)
                added.append(t)

        if added:
            data["tokens"] = current_tokens
            if not data.get("active_token") or data.get("active_token") not in current_tokens:
                data["active_token"] = current_tokens[0]
            self.save_data(data)

        return len(added), added

    def remove_token(self, token: str, reason: str = "Thủ công") -> bool:
        """Xóa một token cụ thể khỏi kho"""
        data = self.load_data()
        tokens = data.get("tokens", [])
        if token not in tokens:
            return False

        idx = tokens.index(token)
        tokens.remove(token)
        data["tokens"] = tokens

        # Nếu vừa xóa token đang dùng, chọn token tiếp theo tại vị trí đó
        if data.get("active_token") == token:
            data["active_token"] = tokens[idx % len(tokens)] if tokens else ""

        exhausted = data.setdefault("exhausted_tokens", [])
        exhausted.append({
            "token": token,
            "removed_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "reason": reason
        })
        self.save_data(data)
        return True

    def rotate_next_token(self) -> str:
        """Chuyển sang token tiếp theo trong kho (vòng tròn)"""
        data = self.load_data()
        tokens = data.get("tokens", [])
        if not tokens:
            return ""
        cur = data.get("active_token", "")
        try:
            idx = tokens.index(cur)
            next_idx = (idx + 1) % len(tokens)
        except ValueError:
            next_idx = 0

        next_token = tokens[next_idx]
        data["active_token"] = next_token
        self.save_data(data)
        return next_token

    def mark_token_exhausted(self, dead_token: str, error_detail: str = "") -> Tuple[str, bool]:
        """
        XỬ LÝ KHI TOKEN HẾT LƯỢT DÙNG (QUOTA EXCEEDED):
        1. Xóa vĩnh viễn token khỏi danh sách tokens.
        2. Lưu lại vào exhausted_tokens kèm thời gian và lý do.
        3. Tự động chuyển ngay sang token kế tiếp.
        4. Gửi tin nhắn Telegram thông báo ngay lập tức cho Admin!
        5. Trả về (new_active_token, has_next).
        """
        data = self.load_data()
        tokens = data.get("tokens", [])

        new_active = ""
        if dead_token in tokens:
            idx = tokens.index(dead_token)
            tokens.remove(dead_token)
            if tokens:
                new_idx = idx % len(tokens)
                new_active = tokens[new_idx]
        elif tokens:
            new_active = tokens[0]

        data["tokens"] = tokens
        data["active_token"] = new_active

        exhausted = data.setdefault("exhausted_tokens", [])
        exhausted.append({
            "token": dead_token,
            "removed_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "reason": error_detail or "Hết lượt dùng (Quota Exceeded)"
        })
        self.save_data(data)

        dead_preview = f"{dead_token[:8]}...{dead_token[-4:]}" if len(dead_token) > 12 else dead_token
        new_preview = f"{new_active[:8]}...{new_active[-4:]}" if (new_active and len(new_active) > 12) else (new_active or "Không còn token nào!")

        # Gửi thông báo Telegram cho Admin
        if new_active:
            msg = (
                f"⚠️ <b>[KIRA AI] TỰ ĐỘNG XOÁ & ĐỔI TOKEN MỚI</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"❌ <b>Token cũ đã hết lượt:</b>\n<code>{dead_preview}</code>\n"
                f"<i>Lý do: {error_detail[:120] if error_detail else 'Hết quota/credits'}</i>\n\n"
                f"🗑️ Đã tự động <b>XÓA VĨNH VIỄN</b> token này khỏi danh sách!\n"
                f"👉 Đã tự động kích hoạt token mới: <code>{new_preview}</code>\n"
                f"📦 Số token sẵn sàng còn lại: <b>{len(tokens)}</b> token.\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"<i>Server tiếp tục tạo ảnh AI liên tục không bị gián đoạn.</i>"
            )
        else:
            msg = (
                f"🚨 <b>[CẢNH BÁO NGUY CẤP] HẾT SẠCH TOKEN KIRA AI!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"❌ Token cuối cùng <code>{dead_preview}</code> đã hết lượt dùng!\n"
                f"<i>Lý do: {error_detail[:120] if error_detail else 'Hết quota/credits'}</i>\n\n"
                f"⚠️ Trong kho hiện tại <b>KHÔNG CÒN TOKEN NÀO</b>!\n"
                f"👉 <b>Admin vui lòng thêm token mới ngay bằng lệnh:</b>\n"
                f"<code>/token &lt;danh_sách_key&gt;</code>\n"
                f"<i>(Có thể dán nhiều key cùng lúc để bot tự xoay vòng)</i>"
            )
        notify_admin_telegram(msg)

        has_next = bool(new_active)
        return new_active, has_next

    def test_token_live(self, token: Optional[str] = None) -> Dict[str, Any]:
        """
        Kiểm tra tính hợp lệ của token trực tiếp với Kira AI API (model kira-2.5-image).
        Gửi payload validation để kiểm tra token mà KHÔNG tốn lượt/credit tạo ảnh.
        """
        check_key = (token or self.get_active_token()).strip()
        if not check_key:
            return {"status": "error", "message": "Chưa có token nào được cấu hình!"}

        headers = {
            "Authorization": f"Bearer {check_key}",
            "Content-Type": "application/json"
        }
        try:
            r = requests.post(
                f"{KIRA_BASE_URL}/images/generations",
                headers=headers,
                json={"model": KIRA_IMAGE_MODEL},
                timeout=10.0
            )
            if r.status_code == 400:
                return {
                    "status": "success",
                    "valid": True,
                    "model": KIRA_IMAGE_MODEL,
                    "message": f"Token hợp lệ! Sẵn sàng tạo ảnh với mô hình {KIRA_IMAGE_MODEL}."
                }
            elif r.status_code in [401, 403]:
                return {
                    "status": "error",
                    "valid": False,
                    "message": f"Token không hợp lệ hoặc không có quyền (HTTP {r.status_code}): {r.text[:120]}"
                }
            elif r.status_code in [402, 429]:
                return {
                    "status": "exhausted",
                    "valid": False,
                    "message": f"Token đã hết lượt dùng hoặc vượt giới hạn (HTTP {r.status_code}): {r.text[:120]}"
                }
            elif r.status_code == 200:
                return {
                    "status": "success",
                    "valid": True,
                    "model": KIRA_IMAGE_MODEL,
                    "message": f"Token hoạt động hoàn hảo! Đã kết nối với mô hình {KIRA_IMAGE_MODEL}."
                }
            else:
                return {
                    "status": "warning",
                    "valid": False,
                    "message": f"Kira AI phản hồi HTTP {r.status_code}: {r.text[:120]}"
                }
        except Exception as e:
            return {"status": "error", "valid": False, "message": f"Lỗi kết nối tới Kira AI: {e}"}

    def clear_all(self):
        """Xóa toàn bộ token trong kho"""
        data = self.load_data()
        data["tokens"] = []
        data["active_token"] = ""
        self.save_data(data)

    def get_dashboard_html(self) -> str:
        """Tạo chuỗi HTML báo cáo tổng quan kho token cho Bot Telegram"""
        data = self.load_data()
        tokens = data.get("tokens", [])
        active = data.get("active_token", "")
        exhausted = data.get("exhausted_tokens", [])

        status_icon = "🟢 Đang hoạt động" if tokens else "🔴 Hết token"
        active_preview = f"<code>{active[:8]}...{active[-4:]}</code>" if (active and len(active) > 12) else (f"<code>{active}</code>" if active else "<i>(Chưa có)</i>")

        html_text = (
            f"🔑 <b>QUẢN LÝ TOKEN KIRA AI ({KIRA_IMAGE_MODEL})</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚡ <b>Trạng thái:</b> {status_icon}\n"
            f"🎯 <b>Token đang dùng:</b> {active_preview}\n"
            f"📦 <b>Tổng số token sẵn sàng:</b> <b>{len(tokens)}</b> token\n"
            f"🗑️ <b>Đã tự động xóa:</b> {len(exhausted)} token hết hạn\n\n"
            f"📋 <b>Danh sách token trong kho:</b>\n"
        )

        if not tokens:
            html_text += "<i>(Kho token đang trống! Dùng /token &lt;danh sách key&gt; để thêm)</i>\n\n"
        else:
            for idx, t in enumerate(tokens[:15], 1):
                t_mask = f"{t[:8]}...{t[-4:]}" if len(t) > 12 else t
                if t == active:
                    html_text += f"<b>{idx}.</b> 🟢 <code>{t_mask}</code> <b>[Đang dùng]</b>\n"
                else:
                    html_text += f"<b>{idx}.</b> ⚪ <code>{t_mask}</code>\n"
            if len(tokens) > 15:
                html_text += f"<i>... và {len(tokens) - 15} token khác.</i>\n"
            html_text += "\n"

        html_text += (
            f"💡 <b>Cách thêm token:</b>\n"
            f"• Gõ: <code>/token &lt;key1&gt; &lt;key2&gt; ...</code>\n"
            f"• Hoặc dán danh sách nhiều key (mỗi dòng 1 key):\n"
            f"<pre>/token\nkira_key1...\nkira_key2...</pre>\n\n"
            f"⚙️ <b>Cơ chế tự động:</b>\n"
            f"Khi key đang dùng hết lượt, server sẽ <b>tự động xóa key đó</b> và chuyển sang key kế tiếp để phục vụ Locket liên tục không bị lỗi!"
        )
        return html_text


# Khởi tạo singleton instance
kira_token_mgr = KiraTokenManager()
