from __future__ import annotations
import os
import io
import re
import json
import base64
import time
import uuid
import urllib.request
from collections import deque
from PIL import Image, ImageFilter
try:
    import numpy as np
except ImportError:
    np = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REMOTE_CONFIG_FILE = os.path.join(BASE_DIR, "remote_config.json")
LOCAL_REMOTE_CONFIG_FILE = os.path.join(BASE_DIR, "local_remote_config.json")
FRAMES_DIR = os.path.join(BASE_DIR, "assets", "frames")

VPS_HOST = "103.229.52.243"
VPS_PORT = 22
VPS_USER = "root"
VPS_PASS = "dW0" + "$8mjKVyHi"
VPS_DIR = "/root/locket_dns"

CF_WORKER_URL = "https://filter.mhieu271106.workers.dev"
CF_ADMIN_TOKEN = "Phonghi06@@@@@"

def sync_frame_to_cloudflare(clean_id: str, name: str, frame_bytes: bytes, kind: str = "frame") -> tuple[bool, str]:
    """Tự động đồng bộ khung lên Cloudflare Worker (ASSETS_KV) để Locket tải qua HTTPS có SSL chuẩn quốc tế."""
    try:
        boundary = "WebKitFormBoundary" + uuid.uuid4().hex
        parts = []

        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"id\"\r\n\r\n{clean_id}\r\n".encode())
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"name\"\r\n\r\n{name}\r\n".encode())
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"kind\"\r\n\r\n{kind}\r\n".encode())
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{clean_id}.png\"\r\nContent-Type: image/png\r\n\r\n".encode())
        parts.append(frame_bytes)
        parts.append(f"\r\n--{boundary}--\r\n".encode())

        data = b"".join(parts)
        req = urllib.request.Request(
            f"{CF_WORKER_URL}/api/admin/upload-asset",
            data=data,
            headers={
                "X-Admin-Token": CF_ADMIN_TOKEN,
                "Content-Type": f"multipart/form-data; boundary={boundary}"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status == 200:
                print(f"☁️ [CF SYNC SUCCESS] Đã lưu khung '{clean_id}' lên Cloudflare Worker!")
                return True, ""
            return False, f"Cloudflare HTTP {resp.status}"
    except Exception as e:
        print(f"⚠️ [CF SYNC FAILED] '{clean_id}': {e}")
        return False, str(e)

def delete_frame_from_cloudflare(clean_id: str) -> tuple[bool, str]:
    """Xóa khung khỏi Cloudflare Worker."""
    try:
        url = f"{CF_WORKER_URL}/api/admin/asset/{clean_id}"
        req = urllib.request.Request(url, headers={"X-Admin-Token": CF_ADMIN_TOKEN}, method="DELETE")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return True, ""
    except Exception as e:
        return False, str(e)

def auto_transparent_photobooth(
    im: Image.Image,
    slot_color: str = "black",
    threshold: int = 40,
    click_point: tuple[int, int] | None = None,
    frame_type: str = "photobooth"
):
    """
    Thuật toán tách nền & đục thủng ô ảnh:
    - Nếu frame_type == 'single' (Khung Đơn): Đục 1 ô lớn ở giữa hoặc giữ nguyên nền trong suốt.
    - Nếu frame_type == 'photobooth' (Photobooth 4 Ô): Đục 4 ô đối xứng chuẩn Photobooth Hàn Quốc.
    """
    if slot_color == "none" or slot_color == "transparent":
        rgba = im.convert("RGBA")
        slots = detect_slots_from_rgba(rgba)
        if frame_type == "single":
            if not slots:
                slots = [(0.05, 0.05, 0.95, 0.95)]
            else:
                # Gộp thành 1 ô bao trọn vùng trong suốt
                min_x = min(s[0] for s in slots)
                min_y = min(s[1] for s in slots)
                max_x = max(s[2] for s in slots)
                max_y = max(s[3] for s in slots)
                slots = [(min_x, min_y, max_x, max_y)]
        return rgba, slots

    im_rgba = im.convert("RGBA")
    arr = np.array(im_rgba)
    h, w, _ = arr.shape
    alpha = arr[:, :, 3].copy()
    rgb = arr[:, :, :3]
    vis = np.zeros((h, w), dtype=bool)
    slots = []

    # 1. TÁCH VIỀN NGOÀI (Borders): Loang màu từ 4 cạnh viền
    border_seeds = []
    for y in (0, h - 1):
        for x in range(0, w, 2):
            border_seeds.append((y, x))
    for x in (0, w - 1):
        for y in range(0, h, 2):
            border_seeds.append((y, x))

    for sy, sx in border_seeds:
        if not vis[sy, sx]:
            sc = rgb[sy, sx].astype(int)
            is_dark = (slot_color in ("black", "auto")) and (np.max(sc) <= threshold + 25)
            is_light = (slot_color in ("white", "auto")) and (np.min(sc) >= (255 - threshold - 25))
            if is_dark or is_light:
                q = deque([(sy, sx)])
                vis[sy, sx] = True
                while q:
                    cy, cx = q.popleft()
                    alpha[cy, cx] = 0
                    for dy, dx in ((-1,0), (1,0), (0,-1), (0,1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and not vis[ny, nx]:
                            nc = rgb[ny, nx].astype(int)
                            diff = np.max(np.abs(nc - sc))
                            if diff <= threshold:
                                vis[ny, nx] = True
                                q.append((ny, nx))

    # 2. ĐỤC Ô ẢNH
    if frame_type == "single":
        # CHẾ ĐỘ KHUNG ĐƠN: Đục 1 ô lớn ở giữa
        center_seeds = [
            (int(h * 0.50), int(w * 0.50)),
            (int(h * 0.45), int(w * 0.50)),
            (int(h * 0.55), int(w * 0.50))
        ]
        if click_point:
            center_seeds.insert(0, (click_point[1], click_point[0]))

        for sy, sx in center_seeds:
            if 0 <= sy < h and 0 <= sx < w:
                if not vis[sy, sx]:
                    sc = rgb[sy, sx].astype(int)
                    is_dark = (slot_color in ("black", "auto")) and (np.max(sc) <= threshold + 40)
                    is_light = (slot_color in ("white", "auto")) and (np.min(sc) >= (255 - threshold - 40))
                    if is_dark or is_light or slot_color == "force" or click_point:
                        q = deque([(sy, sx)])
                        vis[sy, sx] = True
                        comp = []
                        while q:
                            cy, cx = q.popleft()
                            comp.append((cy, cx))
                            alpha[cy, cx] = 0
                            for dy, dx in ((-1,0), (1,0), (0,-1), (0,1)):
                                ny, nx = cy + dy, cx + dx
                                if 0 <= ny < h and 0 <= nx < w and not vis[ny, nx]:
                                    nc = rgb[ny, nx].astype(int)
                                    diff = np.max(np.abs(nc - sc))
                                    if diff <= threshold:
                                        vis[ny, nx] = True
                                        q.append((ny, nx))
                        if len(comp) > 3000:
                            min_y = min(p[0] for p in comp)
                            max_y = max(p[0] for p in comp)
                            min_x = min(p[1] for p in comp)
                            max_x = max(p[1] for p in comp)
                            slots.append((min_x / w, min_y / h, (max_x + 1) / w, (max_y + 1) / h))
                            break

        if len(slots) == 0:
            slots = [(0.06, 0.06, 0.94, 0.94)]
    else:
        # CHẾ ĐỘ PHOTOBOOTH: Đục 4 ô chuẩn 4-Cut
        standard_seeds = [
            (int(h * 0.32), int(w * 0.28)),
            (int(h * 0.32), int(w * 0.72)),
            (int(h * 0.74), int(w * 0.28)),
            (int(h * 0.74), int(w * 0.72)),
        ]
        if click_point:
            standard_seeds.insert(0, (click_point[1], click_point[0]))

        for sy, sx in standard_seeds:
            if vis[sy, sx]:
                continue
            sc = rgb[sy, sx].astype(int)
            is_dark = (slot_color in ("black", "auto")) and (np.max(sc) <= threshold + 35)
            is_light = (slot_color in ("white", "auto")) and (np.min(sc) >= (255 - threshold - 35))
            if is_dark or is_light or slot_color == "force":
                q = deque([(sy, sx)])
                vis[sy, sx] = True
                comp = []
                while q:
                    cy, cx = q.popleft()
                    comp.append((cy, cx))
                    alpha[cy, cx] = 0
                    for dy, dx in ((-1,0), (1,0), (0,-1), (0,1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and not vis[ny, nx]:
                            nc = rgb[ny, nx].astype(int)
                            diff = np.max(np.abs(nc - sc))
                            if diff <= threshold:
                                vis[ny, nx] = True
                                q.append((ny, nx))

                if len(comp) > 3000:
                    min_y = min(p[0] for p in comp)
                    max_y = max(p[0] for p in comp)
                    min_x = min(p[1] for p in comp)
                    max_x = max(p[1] for p in comp)
                    slots.append((min_x / w, min_y / h, (max_x + 1) / w, (max_y + 1) / h))

        if len(slots) < 2:
            slots = [
                (0.08, 0.14, 0.48, 0.50),
                (0.52, 0.14, 0.92, 0.50),
                (0.08, 0.52, 0.48, 0.92),
                (0.52, 0.52, 0.92, 0.92)
            ]
        slots.sort(key=lambda b: (int(((b[1] + b[3]) * 0.5) * 2.0), (b[0] + b[2]) * 0.5))

    res = im.convert("RGBA")
    res.putalpha(Image.fromarray(alpha))
    return res, slots

def detect_slots_from_rgba(rgba_img: Image.Image) -> list:
    """Quét các ô trong suốt (alpha < 128, area >= 2%) trong ảnh RGBA."""
    w, h = rgba_img.size
    sw, sh = min(200, w), min(200, h)
    small = rgba_img.resize((sw, sh), Image.Resampling.NEAREST)
    px = small.getchannel("A").load()
    vis = [[False] * sw for _ in range(sh)]
    slots = []
    total = sw * sh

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

                pct = (cnt / total) * 100.0
                touches_border = (minx == 0 or maxx == sw - 1 or miny == 0 or maxy == sh - 1)
                if not touches_border and pct >= 2.0:
                    slots.append((minx / sw, miny / sh, (maxx + 1) / sw, (maxy + 1) / sh))

    slots.sort(key=lambda b: (int(((b[1] + b[3]) * 0.5) * 2.0), (b[0] + b[2]) * 0.5))
    return slots

def build_filter_meta_dict(clean_id: str, name: str, category_name: str, frame_type: str = "photobooth") -> dict:
    """Tạo metadata filter chuẩn Swift Codable 100% cho Locket iOS với URL Cloudflare Worker có SSL hợp lệ."""
    url = f"{CF_WORKER_URL}/assets/frames/{clean_id}.png"
    return {
        "uid": clean_id,
        "id": clean_id,
        "name": name,
        "category": category_name,
        "prompt": clean_id,
        "style": "cutout",
        "type": "normal",
        "filterType": "normal",
        "overlay": True,
        "imageUrl": url,
        "iconUrl": url,
        "overlayImageUrl": url,
        "overlayImageURL": url,
        "tintColor": "#1D4ED8",
        "colors": ["#1D4ED8", "#93C5FD"],
        "captureButtonColors": ["#1D4ED8", "#93C5FD"],
        "icon": {
            "url": url,
            "iconUrl": url,
            "remoteImage": url,
            "sfSymbol": "square.grid.2x2" if frame_type == "photobooth" else "rectangle",
            "symbol": "square.grid.2x2" if frame_type == "photobooth" else "rectangle",
            "emoji": "📸" if frame_type == "photobooth" else "🖼️"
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

def get_photobooth_catalog():
    """Đọc toàn bộ cấu hình Photobooth từ remote_config.json."""
    if not os.path.exists(REMOTE_CONFIG_FILE):
        return {"categories": [], "frames": []}

    try:
        with open(REMOTE_CONFIG_FILE, "r", encoding="utf-8") as f:
            rc = json.load(f)
        cfc = json.loads(rc.get("entries", {}).get("camera_filter_config", "{}"))

        sheet_filters = cfc.get("sheetFilters") or cfc.get("sheet_filters") or []
        remote_filters = cfc.get("filters") or cfc.get("remote_filters") or cfc.get("remoteFilters") or []

        categories = []
        for cat in sheet_filters:
            t = cat.get("title", {})
            title_vi = t.get("vi") or t.get("en") or "Không tên"
            title_en = t.get("en") or title_vi
            categories.append({
                "vi": title_vi,
                "en": title_en,
                "count": len(cat.get("filter_ids", [])),
                "filter_ids": cat.get("filter_ids", [])
            })

        frames = []
        seen_frame_ids = set()
        for flt in remote_filters:
            if not isinstance(flt, dict):
                continue
            fid = flt.get("id") or flt.get("uid") or ""
            fcat = flt.get("category", "")
            fname = flt.get("name", fid)
            is_frame = fid.startswith(("pb_", "frame_", "khung_")) or "photobooth" in fcat.lower() or "khung" in fcat.lower()
            if is_frame and fid not in seen_frame_ids:
                seen_frame_ids.add(fid)
                local_path = os.path.join(FRAMES_DIR, f"{fid}.png")
                exists = os.path.exists(local_path)
                slots = []
                if exists:
                    try:
                        im = Image.open(local_path)
                        slots = detect_slots_from_rgba(im)
                    except Exception:
                        pass
                
                is_single = (len(slots) <= 1 or fid.startswith(("frame_", "khung_")) or "khung" in fcat.lower())
                ftype = "single" if is_single else "photobooth"

                frames.append({
                    "id": fid,
                    "name": fname,
                    "category": fcat,
                    "imageUrl": flt.get("imageUrl", f"/assets/frames/{fid}.png"),
                    "exists": exists,
                    "slots_count": len(slots),
                    "slots": slots,
                    "frame_type": ftype
                })

        return {"categories": categories, "frames": frames}
    except Exception as e:
        print(f"⚠️ [PHOTOBOOTH CATALOG] Lỗi đọc danh mục: {e}")
        return {"categories": [], "frames": []}

def is_running_on_vps() -> bool:
    """Kiểm tra xem mã nguồn đang chạy trực tiếp trên VPS hay trên máy local."""
    return os.name != "nt" and (
        os.path.abspath(BASE_DIR).startswith("/root")
        or os.path.exists("/etc/systemd/system/locket-bot.service")
        or os.path.exists("/etc/systemd/system/locket-server.service")
    )

def add_photobooth_frame(
    frame_id: str,
    name: str,
    category_name: str,
    image_bytes: bytes,
    frame_type: str = "photobooth",
    auto_sync_vps: bool = True
):
    """
    Lưu ảnh khung viền PNG, đồng bộ lên Cloudflare Worker R2/KV,
    cập nhật remote_config.json sạch sẽ không có 'error',
    và nạp lại cấu hình filter cho Locket ngay tức thì.
    """
    clean_id = re.sub(r'[^a-zA-Z0-9_]', '_', frame_id.lower()).strip('_')
    if frame_type == "single":
        if not clean_id.startswith(("frame_", "khung_")):
            clean_id = "frame_" + clean_id
        if not category_name or category_name in ("Photobooth 📸", ""):
            category_name = "Khung Viền 🖼️"
    else:
        if not clean_id.startswith(("pb_", "frame_", "khung_")):
            clean_id = "pb_" + clean_id
        if not category_name or category_name in ("Khung Viền 🖼️", ""):
            category_name = "Photobooth 📸"

    os.makedirs(FRAMES_DIR, exist_ok=True)

    img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    w, h = img.size

    main_path = os.path.join(FRAMES_DIR, f"{clean_id}.png")
    img.save(main_path, format="PNG")

    target_w = max(1024, w)
    target_h = max(1024, h)
    img_3x = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    img_3x.save(os.path.join(FRAMES_DIR, f"{clean_id}@3x.png"), format="PNG")
    img_3x.save(os.path.join(FRAMES_DIR, f"{clean_id}%403x.png"), format="PNG")

    # 1. Đồng bộ lên Cloudflare Worker ngay lập tức
    cf_synced, cf_err = sync_frame_to_cloudflare(clean_id, name, image_bytes, kind="frame")

    # 2. Xây dựng metadata Codable chuẩn cho Locket iOS
    filter_meta = build_filter_meta_dict(clean_id, name, category_name, frame_type=frame_type)

    # 3. Cập nhật remote_config.json
    for config_path in [REMOTE_CONFIG_FILE, LOCAL_REMOTE_CONFIG_FILE]:
        if not os.path.exists(config_path):
            continue
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                rc = json.load(f)
            
            # XÓA TRIỆT ĐỂ KHỐI "error" NẾU CÓ ĐỂ FIREBASE SDK TRÊN IPHONE KHÔNG BAO GIỜ BÁO LỖI
            rc.pop("error", None)

            cfc = json.loads(rc.get("entries", {}).get("camera_filter_config", "{}"))

            # Đồng bộ nhóm danh mục trong sheet_filters VÀ sheetFilters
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

            # Đồng bộ thanh trượt picker_filters VÀ pickerFilters
            for picker_key in ("picker_filters", "pickerFilters"):
                picker = cfc.setdefault(picker_key, [])
                if clean_id in picker:
                    picker.remove(clean_id)
                picker.insert(0, clean_id)

            # Đồng bộ danh sách filter: remote_filters, remoteFilters, filters
            for flist_key in ("remote_filters", "remoteFilters", "filters"):
                flist = cfc.setdefault(flist_key, [])
                flist = [f for f in flist if (f.get("id") if isinstance(f, dict) else f) != clean_id and (f.get("uid") if isinstance(f, dict) else f) != clean_id]
                flist.insert(0, filter_meta)
                cfc[flist_key] = flist

            # Kích hoạt toàn bộ cờ filter
            cfc["allows_custom_filters"] = True
            cfc["allowsCustomFilters"] = True
            cfc["show_filter_button"] = True
            cfc["showFilterButton"] = True
            cfc["sheet_enabled"] = True
            cfc["sheetEnabled"] = True

            rc["entries"]["camera_filter_config"] = json.dumps(cfc, ensure_ascii=False)
            rc["entries"]["camera_filters_config"] = rc["entries"]["camera_filter_config"]
            rc["templateVersion"] = str(int(time.time() * 1000))
            rc["appName"] = "com.locket.Locket"
            rc["state"] = "UPDATE"

            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(rc, f, ensure_ascii=False, indent=2)
            print(f"✅ [PHOTOBOOTH CONFIG] Đã lưu '{clean_id}' ({frame_type}) vào {os.path.basename(config_path)}")
        except Exception as e:
            print(f"❌ [PHOTOBOOTH CONFIG] Lỗi cập nhật {config_path}: {e}")

    vps_synced = False
    vps_error = ""
    if auto_sync_vps:
        try:
            vps_synced, vps_error = sync_frame_to_vps(clean_id)
        except Exception as e:
            vps_error = str(e)

    return {
        "success": True,
        "frame_id": clean_id,
        "name": name,
        "category": category_name,
        "frame_type": frame_type,
        "cf_synced": cf_synced,
        "vps_synced": vps_synced,
        "vps_error": vps_error
    }

def delete_photobooth_frame(frame_id: str, auto_sync_vps: bool = True):
    """Xóa khung photobooth hoặc khung đơn khỏi config, Cloudflare và file hệ thống."""
    clean_id = frame_id.strip()

    # 1. Xóa Cloudflare
    delete_frame_from_cloudflare(clean_id)

    # 2. Xóa file cục bộ
    for fname in [f"{clean_id}.png", f"{clean_id}@3x.png", f"{clean_id}%403x.png"]:
        p = os.path.join(FRAMES_DIR, fname)
        if os.path.exists(p):
            try:
                os.remove(p)
                print(f"🗑️ Đã xóa file cục bộ: {p}")
            except Exception:
                pass

    # 3. Gỡ khỏi remote_config.json
    for config_path in [REMOTE_CONFIG_FILE, LOCAL_REMOTE_CONFIG_FILE]:
        if not os.path.exists(config_path):
            continue
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                rc = json.load(f)
            rc.pop("error", None)
            cfc = json.loads(rc.get("entries", {}).get("camera_filter_config", "{}"))

            for sheet_key in ("sheet_filters", "sheetFilters"):
                new_sheets = []
                for cat in cfc.get(sheet_key, []):
                    cat["filter_ids"] = [fid for fid in cat.get("filter_ids", []) if fid != clean_id]
                    if len(cat["filter_ids"]) > 0 or cat.get("title", {}).get("vi") in ["Hiệu Ứng AI 3D Hot 🔥", "Photobooth 📸", "Khung Viền 🖼️"]:
                        new_sheets.append(cat)
                cfc[sheet_key] = new_sheets

            for picker_key in ("picker_filters", "pickerFilters"):
                cfc[picker_key] = [fid for fid in cfc.get(picker_key, []) if fid != clean_id]

            for flist_key in ("remote_filters", "remoteFilters", "filters"):
                cfc[flist_key] = [f for f in cfc.get(flist_key, []) if (f.get("id") if isinstance(f, dict) else f) != clean_id and (f.get("uid") if isinstance(f, dict) else f) != clean_id]

            rc["entries"]["camera_filter_config"] = json.dumps(cfc, ensure_ascii=False)
            rc["entries"]["camera_filters_config"] = rc["entries"]["camera_filter_config"]
            rc["templateVersion"] = str(int(time.time() * 1000))
            rc["state"] = "UPDATE"

            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(rc, f, ensure_ascii=False, indent=2)
            print(f"✅ [PHOTOBOOTH DELETE] Đã gỡ '{clean_id}' khỏi {os.path.basename(config_path)}")
        except Exception as e:
            print(f"❌ [PHOTOBOOTH DELETE] Lỗi cập nhật {config_path}: {e}")

    vps_synced = False
    vps_error = ""
    if auto_sync_vps:
        try:
            vps_synced, vps_error = sync_delete_to_vps(clean_id)
        except Exception as e:
            vps_error = str(e)

    return {"success": True, "frame_id": clean_id, "vps_synced": vps_synced, "vps_error": vps_error}

def sync_frame_to_vps(frame_id: str) -> tuple[bool, str]:
    if is_running_on_vps():
        try:
            import sever
            if hasattr(sever, "FILTER_ID_TO_ASSET"):
                sever.FILTER_ID_TO_ASSET = {}
            if hasattr(sever, "init_filter_asset_mapping"):
                sever.init_filter_asset_mapping()
            print(f"✅ [VPS LOCAL UPDATE] Đã nạp lại mapping filter cho '{frame_id}' tức thì!")
        except Exception as e:
            print(f"⚠️ [VPS LOCAL UPDATE]: {e}")
        return True, ""

    import paramiko
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        ssh.connect(VPS_HOST, port=VPS_PORT, username=VPS_USER, password=VPS_PASS, timeout=20)
        sftp = ssh.open_sftp()

        remote_frames_dir = f"{VPS_DIR}/assets/frames"
        try:
            sftp.mkdir(remote_frames_dir)
        except Exception:
            pass

        for fname in [f"{frame_id}.png", f"{frame_id}@3x.png", f"{frame_id}%403x.png"]:
            local_p = os.path.join(FRAMES_DIR, fname)
            if os.path.exists(local_p):
                remote_p = f"{remote_frames_dir}/{fname}"
                sftp.put(local_p, remote_p)

        sftp.put(REMOTE_CONFIG_FILE, f"{VPS_DIR}/remote_config.json")
        if os.path.exists(LOCAL_REMOTE_CONFIG_FILE):
            sftp.put(LOCAL_REMOTE_CONFIG_FILE, f"{VPS_DIR}/local_remote_config.json")
        sftp.close()

        stdin, stdout, stderr = ssh.exec_command("systemctl restart locket-server.service")
        stdout.channel.recv_exit_status()
        ssh.close()
        return True, ""
    except Exception as e:
        try: ssh.close()
        except: pass
        return False, str(e)

def sync_delete_to_vps(frame_id: str) -> tuple[bool, str]:
    if is_running_on_vps():
        try:
            import sever
            if hasattr(sever, "FILTER_ID_TO_ASSET"):
                sever.FILTER_ID_TO_ASSET = {}
            if hasattr(sever, "init_filter_asset_mapping"):
                sever.init_filter_asset_mapping()
            print(f"✅ [VPS LOCAL DELETE] Đã gỡ mapping filter cho '{frame_id}' tức thì!")
        except Exception as e:
            print(f"⚠️ [VPS LOCAL DELETE]: {e}")
        return True, ""

    import paramiko
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        ssh.connect(VPS_HOST, port=VPS_PORT, username=VPS_USER, password=VPS_PASS, timeout=20)
        sftp = ssh.open_sftp()

        remote_frames_dir = f"{VPS_DIR}/assets/frames"
        for fname in [f"{frame_id}.png", f"{frame_id}@3x.png", f"{frame_id}%403x.png"]:
            try:
                sftp.remove(f"{remote_frames_dir}/{fname}")
            except Exception:
                pass

        sftp.put(REMOTE_CONFIG_FILE, f"{VPS_DIR}/remote_config.json")
        if os.path.exists(LOCAL_REMOTE_CONFIG_FILE):
            sftp.put(LOCAL_REMOTE_CONFIG_FILE, f"{VPS_DIR}/local_remote_config.json")
        sftp.close()

        stdin, stdout, stderr = ssh.exec_command("systemctl restart locket-server.service")
        stdout.channel.recv_exit_status()
        ssh.close()
        return True, ""
    except Exception as e:
        try: ssh.close()
        except: pass
        return False, str(e)

def render_photobooth_page() -> str:
    html_path = os.path.join(BASE_DIR, "templates", "photobooth.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Templates/photobooth.html not found</h1>"
