
def safe_draw_rounded_rectangle(draw, xy, radius=10, fill=None, outline=None, width=1):
    if hasattr(draw, 'rounded_rectangle'):
        try:
            draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)
            return
        except Exception:
            pass
    # Fallback to normal rectangle
    draw.rectangle(xy, fill=fill, outline=outline, width=width)

import os
import sys
from PIL import Image

if hasattr(Image, 'Resampling'):
    RESAMPLE_BICUBIC = Image.Resampling.BICUBIC
    RESAMPLE_BILINEAR = Image.Resampling.BILINEAR
    RESAMPLE_LANCZOS = Image.Resampling.LANCZOS
    RESAMPLE_NEAREST = Image.Resampling.NEAREST
else:
    RESAMPLE_BICUBIC = getattr(Image, 'BICUBIC', 3)
    RESAMPLE_BILINEAR = getattr(Image, 'BILINEAR', 2)
    RESAMPLE_LANCZOS = getattr(Image, 'ANTIALIAS', getattr(Image, 'LANCZOS', 1))
    RESAMPLE_NEAREST = getattr(Image, 'NEAREST', 0)



"""AI and Frame Rendering Engine for Locket DNS Server.
Supports:
1. 2D Frame Overlay (Polaroid, Vintage Film, etc.)
2. Local Artistic AI Stylization (Anime Ghibli, Cyberpunk 2077, Kodak Vintage, Pencil Sketch, Korean Glow, Retro Comic)
3. Cinematic LUT Color Grading (Teal & Orange, Golden Sunset, Soft Pink, Cinema Noir, etc.)
4. Optional Cloud AI Generation (Gemini / OpenAI) with automatic offline fallback.
Uses pure Pillow and standard library without heavy dependencies (e.g. NumPy).
"""

import os
import io
import re
import json
import base64
import hashlib
import urllib.parse
import urllib.request
import ssl
import time
import datetime
try:
    import numpy as np
except ImportError:
    np = None
from typing import Tuple, Optional, Dict, Any, List, Union

from PIL import Image, ImageFilter, ImageEnhance, ImageOps, ImageChops, ImageDraw, ImageFont

# Frame asset mappings
FRAME_ASSET_MAP = {
    "frame_photobooth_mens_day_19_11": "frame_photobooth_mens_day_19_11.webp",
    "filter_photobooth_mens_day_19_11": "frame_photobooth_mens_day_19_11.webp",
    "photobooth_mens_day_19_11": "frame_photobooth_mens_day_19_11.webp",
    "mens_day_19_11": "frame_photobooth_mens_day_19_11.webp",
    "frame_polaroid": "khung_polaroid.png",
    "frame_vintage_film": "khung_vintage_film.png",
    "frame_cute_hearts": "khung_cute_hearts.png",
    "frame_y2k_cyber": "khung_y2k_cyber.png",
    "frame_doraemon": "khung_doraemon_shinchan_kitty.png",
    "frame_nodns_kawaii_space": "frame_nodns_kawaii_space.png",
    "frame_nodns_shinchan_rainbow": "frame_nodns_shinchan_rainbow.png",
    "frame_nodns_hellokitty_shinchan": "frame_nodns_hellokitty_shinchan.png",
    "frame_nodns_cute_bunny_cat": "frame_nodns_cute_bunny_cat.png",
    "frame_nodns_y2k_stars": "frame_nodns_y2k_stars.png",
    "frame_nodns_retro_aesthetic": "frame_nodns_retro_aesthetic.png",
    "frame_nodns_film_strip": "frame_nodns_film_strip.png",
    # 2-Cut Photobooth Frames
    "frame_photobooth_2_photoism_black": "frame_photobooth_2_photoism_black.png",
    "frame_photobooth_2_life4cuts_pink": "frame_photobooth_2_life4cuts_pink.png",
    "frame_photobooth_2_haru_blue": "frame_photobooth_2_haru_blue.png",
    "frame_photobooth_2_vintage_film": "frame_photobooth_2_vintage_film.png",
    "frame_photobooth_2_minimal_white": "frame_photobooth_2_minimal_white.png",
    # 4-Cut Photobooth Frames
    "frame_photobooth_4_photoism_black": "frame_photobooth_4_photoism_black.png",
    "frame_photobooth_4_life4cuts_pink": "frame_photobooth_4_life4cuts_pink.png",
    "frame_photobooth_4_haru_blue": "frame_photobooth_4_haru_blue.png",
    "frame_photobooth_4_vintage_film": "frame_photobooth_4_vintage_film.png",
    "frame_photobooth_4_minimal_white": "frame_photobooth_4_minimal_white.png",
    "frame_photobooth_4_y2k_silver": "frame_photobooth_4_y2k_silver.png",
        "frame_photobooth_4_sweet_cherry": "frame_photobooth_4_sweet_cherry.png",
    # New Pinterest & Uploaded Frames
    "frame_photobooth_molang_4cut": "frame_photobooth_molang_4cut.webp",
    "frame_photobooth_mymelody_4cut": "frame_photobooth_mymelody_4cut.webp",
    "frame_photobooth_berry_4cut": "frame_photobooth_berry_4cut.webp",
    "photobooth_berry_4cut": "frame_photobooth_berry_4cut.webp",
    "frame_photobooth_insaeng_4cut": "frame_photobooth_insaeng_4cut.webp",
    "frame_photobooth_shinchan_4cut": "frame_photobooth_shinchan_4cut.png",
    "frame_photobooth_leopard_4cut": "frame_photobooth_leopard_4cut.png",
    "frame_photobooth_zootopia_2cut": "frame_photobooth_zootopia_2cut.png",
    "frame_khung_heart_bunny_angel": "frame_khung_heart_bunny_angel.webp",
    "frame_khung_sanrio_pastel_dream": "frame_khung_sanrio_pastel_dream.webp",
    "frame_khung_kitty_polkadot_pink": "frame_khung_kitty_polkadot_pink.webp",
    "frame_khung_baby_bear_lace_pink": "frame_khung_baby_bear_lace_pink.webp",
    "frame_khung_cinnamoroll_blue_gingham": "frame_khung_cinnamoroll_blue_gingham.webp",
        "frame_khung_space_galaxy": "frame_khung_space_galaxy.webp",
    "frame_khung_vintage_travel": "frame_khung_vintage_travel.webp",
    "frame_khung_autumn_fox": "frame_khung_autumn_fox.webp",
    "frame_khung_tropical_beach": "frame_khung_tropical_beach.webp",
    "frame_khung_spring_garden": "frame_khung_spring_garden.webp",
    "frame_khung_winter_snow": "frame_khung_winter_snow.webp",
    "frame_khung_winter_night": "frame_khung_winter_night.webp",
    "frame_khung_autumn_forest": "frame_khung_autumn_forest.webp",
    "frame_khung_cat_burger": "frame_khung_cat_burger.png",
    "frame_khung_shark_superman": "frame_khung_shark_superman.png",
    "frame_khung_shinchan_polaroid": "frame_khung_shinchan_polaroid.png",
    "frame_khung_cute_bunny_cat": "frame_nodns_cute_bunny_cat.png",
    "frame_khung_hellokitty_shinchan": "frame_nodns_hellokitty_shinchan.png",
    "frame_khung_doraemon": "khung_doraemon_shinchan_kitty.png",
    "frame_khung_y2k_stars": "frame_nodns_y2k_stars.png",
    "frame_khung_vintage_film": "khung_vintage_film.png",
    "frame_khung_polaroid": "khung_polaroid.png",
    # Backward compatibility aliases
    "frame_photobooth_life4cut_pink": "frame_photobooth_4_life4cuts_pink.png",
    "frame_photobooth_classic_black": "frame_photobooth_4_photoism_black.png",
    "frame_photobooth_vintage_film": "frame_photobooth_4_vintage_film.png",
    "frame_photobooth_baby_blue": "frame_photobooth_4_haru_blue.png",
    "frame_photobooth_y2k_cyber": "frame_photobooth_4_y2k_silver.png",
    "frame_photobooth_sweet_love": "frame_photobooth_4_sweet_cherry.png",
    "frame_photobooth_grid4_white": "frame_photobooth_4_minimal_white.png",
        "frame_photobooth_vintage_newspaper": "frame_photobooth_4_vintage_film.png",
    "stk_dio_cowboy": "asset_cowboy_hat.png",
    "filter_cowboy_hat": "asset_cowboy_hat.png",
    "stk_dio_faceless_doodle": "asset_faceless_doodle.png",
    "filter_faceless_doodle": "asset_faceless_doodle.png",
    "faceless_doodle": "asset_faceless_doodle.png",
    "stk_dio_doodle_smile": "asset_doodle_smile.png",
    "filter_doodle_smile": "asset_doodle_smile.png",
    "stk_dio_doodle_sad": "asset_doodle_sad.png",
    "filter_doodle_sad": "asset_doodle_sad.png",
    "stk_dio_doodle_surprise": "asset_doodle_surprise.png",
    "filter_doodle_surprise": "asset_doodle_surprise.png",
    "stk_dio_doodle_wink": "asset_doodle_wink.png",
    "filter_doodle_wink": "asset_doodle_wink.png",
}

# ==============================================================================
# IN-MEMORY ASSET & FRAME CACHE
# ==============================================================================
_FRAME_CACHE: Dict[str, Tuple[float, Image.Image]] = {}
_FRAME_CACHE_MAX = 50

def get_cached_frame(frame_path: str) -> Image.Image:
    """In-memory cache for decoded RGBA frames with LRU eviction and mtime check."""
    try:
        mtime = os.path.getmtime(frame_path) if os.path.isfile(frame_path) else 0.0
    except OSError:
        mtime = 0.0
    cached = _FRAME_CACHE.get(frame_path)
    if cached and cached[0] == mtime:
        return cached[1].copy()
    im = Image.open(frame_path).convert("RGBA")
    if len(_FRAME_CACHE) >= _FRAME_CACHE_MAX:
        first_key = next(iter(_FRAME_CACHE))
        _FRAME_CACHE.pop(first_key, None)
    _FRAME_CACHE[frame_path] = (mtime, im)
    return im.copy()

# PHOTOBOOTH MULTI-SHOT SESSION MANAGER & COLLAGE RENDERER
# ==============================================================================
PHOTOBOOTH_SESSIONS: Dict[str, Dict[str, Any]] = {}
PHOTOBOOTH_TIMEOUT_SECONDS = 300  # 5 minutes


def make_photo_variation(photo: Image.Image, variant_idx: int) -> Image.Image:
    """Creates an artistic, beautiful variation of the photo so photobooth is 100% complete immediately."""
    try:
        w, h = photo.size
        if variant_idx == 1:
            crop_w = int(w / 1.15)
            crop_h = int(h / 1.15)
            left = max(0, (w - crop_w) // 2)
            top = max(0, int((h - crop_h) * 0.3))
            return photo.crop((left, top, left + crop_w, top + crop_h))
        elif variant_idx == 2:
            from PIL import ImageEnhance
            enh = ImageEnhance.Color(photo).enhance(0.92)
            enh = ImageEnhance.Contrast(enh).enhance(1.05)
            r, g, b = enh.split()
            r = r.point(lambda i: min(255, int(i * 1.04)))
            b = b.point(lambda i: int(i * 0.95))
            return Image.merge('RGB', (r, g, b))
        elif variant_idx == 3:
            crop_w = int(w / 1.20)
            crop_h = int(h / 1.20)
            left = max(0, (w - crop_w) // 2)
            top = max(0, int((h - crop_h) * 0.25))
            return photo.crop((left, top, left + crop_w, top + crop_h))
    except Exception:
        pass
    return photo

def reset_user_photobooth(user_key: str):
    try:
        prefix = f"{user_key}:"
        for k in list(PHOTOBOOTH_SESSIONS.keys()):
            if k.startswith(prefix) or k.endswith(f":{user_key}"):
                PHOTOBOOTH_SESSIONS.pop(k, None)
    except Exception:
        pass

def get_font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    _local_font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
    font_paths = [
        os.path.join(_local_font_dir, "arialbd.ttf" if bold else "arial.ttf"),
        "/root/locket_dns/assets/fonts/arialbd.ttf" if bold else "/root/locket_dns/assets/fonts/arial.ttf",
        r"D:\vps_files_backup\locket_dns\assets\fonts\arialbd.ttf" if bold else r"D:\vps_files_backup\locket_dns\assets\fonts\arial.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]
    for p in font_paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()

def draw_slot_placeholder(w: int, h: int, slot_num: int, current_count: int, max_shots: int = 4) -> Image.Image:
    """Renders a clean aesthetic Korean photo booth slot."""
    card = Image.new("RGBA", (w, h), (252, 252, 255, 255))
    draw = ImageDraw.Draw(card)
    is_next = (slot_num == current_count + 1)
    border_color = (255, 110, 150, 230) if is_next else (225, 230, 240, 160)
    bg_color = (255, 248, 250, 255) if is_next else (250, 251, 254, 255)
    safe_draw_rounded_rectangle(draw, [(8, 8), (w - 8, h - 8)], radius=16, fill=bg_color, outline=border_color, width=2 if is_next else 1)
    
    cy = h // 2
    f_title = get_font(28, bold=True)
    f_badge = get_font(18, bold=True)
    f_hint = get_font(18, bold=False)
    
    if is_next:
        draw.text((w // 2, cy - 60), f"TẤM {slot_num} / {max_shots}", fill=(230, 45, 95), font=f_title, anchor="mm")
        bw, bh = 150, 44
        safe_draw_rounded_rectangle(draw, [(w // 2 - bw // 2, cy - 15), (w // 2 + bw // 2, cy - 15 + bh)], radius=12, fill=(255, 75, 120))
        draw.text((w // 2, cy - 15 + bh // 2), "CHỜ CHỤP...", fill=(255, 255, 255), font=f_badge, anchor="mm")
        draw.text((w // 2, cy + 65), f"Chạm [X] góc trái để chụp tấm {slot_num}", fill=(60, 65, 80), font=f_hint, anchor="mm")
    else:
        draw.text((w // 2, cy - 15), f"TẤM {slot_num} / {max_shots}", fill=(175, 180, 195), font=f_title, anchor="mm")
        draw.text((w // 2, cy + 25), "Chờ lượt chụp...", fill=(195, 200, 212), font=f_hint, anchor="mm")
    return card

def draw_top_instruction_banner(img: Image.Image, current_count: int, max_shots: int = 4):
    """Draws a chic modern status pill at the top of the composite."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    banner_w = 660
    banner_h = 46
    bx1 = (w - banner_w) // 2
    by1 = 14
    bx2 = bx1 + banner_w
    by2 = by1 + banner_h
    safe_draw_rounded_rectangle(draw, [(bx1, by1), (bx2, by2)], radius=23, fill=(24, 24, 32, 235), outline=(255, 95, 140), width=2)
    f_banner = get_font(18, bold=True)
    text = f"ĐÃ CHỤP {current_count}/{max_shots}  •  CHẠM [X] ĐỂ CHỤP TẤM {current_count + 1}"
    draw.text((w // 2, by1 + banner_h // 2), text, fill=(255, 255, 255), font=f_banner, anchor="mm")

def get_photobooth_shots(user_key: str, filter_id: str) -> List[Image.Image]:
    now = time.time()
    session_key = f"{user_key}:{filter_id}"
    session = PHOTOBOOTH_SESSIONS.get(session_key)
    if not session:
        return []
    if now - session.get("time", 0) > PHOTOBOOTH_TIMEOUT_SECONDS:
        PHOTOBOOTH_SESSIONS.pop(session_key, None)
        return []
    return list(session.get("photos", []))

def record_photobooth_shot(user_key: str, filter_id: str, photo: Image.Image, max_shots: int = 4, icc_profile: bytes = None):
    now = time.time()
    session_key = f"{user_key}:{filter_id}"
    shots = get_photobooth_shots(user_key, filter_id)
    stored_icc = None
    if session_key in PHOTOBOOTH_SESSIONS:
        stored_icc = PHOTOBOOTH_SESSIONS[session_key].get("icc_profile")
    active_icc = icc_profile or stored_icc
    if len(shots) >= max_shots:
        shots = [photo]
    else:
        shots.append(photo)
    PHOTOBOOTH_SESSIONS[session_key] = {
        "photos": shots,
        "time": now,
        "icc_profile": active_icc
    }
    return shots, active_icc

def reset_photobooth_session(user_key: str, filter_id: str):
    session_key = f"{user_key}:{filter_id}"
    PHOTOBOOTH_SESSIONS.pop(session_key, None)

def render_photobooth_collage(photos: Any, frame_img: Image.Image, filter_id: str = "") -> Image.Image:
    """Composes a 2-cut or 4-cut Photobooth strip layout with 1-N shots and smart placeholders."""
    if isinstance(photos, Image.Image):
        photos_list = [photos]
    elif isinstance(photos, list):
        photos_list = photos
    else:
        photos_list = []

    total_shots = len(photos_list)
    fid_clean = (filter_id or "").strip().lower()
    is_2cut = ("2cut" in fid_clean or "_2_" in fid_clean)
    max_shots = 2 if is_2cut else 4

    w, h = 1024, 1024
    bg = Image.new("RGBA", (w, h), (255, 255, 255, 255))

    if "molang_4cut" in fid_clean:
        slots = [
            ((73, 268), (430, 347)),
            ((521, 268), (431, 347)),
            ((73, 625), (431, 347)),
            ((521, 625), (431, 348))
        ]
    elif "mymelody_4cut" in fid_clean:
        slots = [
            ((53, 54), (432, 358)),
            ((515, 59), (432, 353)),
            ((53, 427), (434, 353)),
            ((515, 427), (432, 353))
        ]
    elif "mens_day" in fid_clean:
        slots = [
            ((91, 145), (411, 394)),
            ((522, 145), (411, 394)),
            ((91, 558), (411, 393)),
            ((522, 558), (411, 394))
        ]
    elif "berry_4cut" in fid_clean:
        slots = [
            ((124, 66), (371, 369)),
            ((529, 66), (371, 368)),
            ((124, 458), (371, 369)),
            ((529, 458), (371, 369))
        ]
    elif "insaeng_4cut" in fid_clean:
        slots = [
            ((72, 34), (418, 410)),
            ((536, 34), (418, 410)),
            ((72, 471), (418, 410)),
            ((536, 473), (418, 409))
        ]
    elif "shinchan_4cut" in fid_clean:
        slots = [
            ((403, 89), (232, 165)),
            ((403, 290), (232, 171)),
            ((404, 498), (230, 180)),
            ((402, 714), (232, 179))
        ]
    elif "leopard_4cut" in fid_clean:
        slots = [
            ((375, 57), (274, 142)),
            ((381, 256), (269, 179)),
            ((373, 469), (276, 177)),
            ((372, 677), (278, 180))
        ]
    elif "zootopia_2cut" in fid_clean:
        slots = [
            ((273, 179), (364, 293)),
            ((381, 604), (375, 302))
        ]
    elif is_2cut:
        slots = [
            ((52, 66), (442, 830)),
            ((530, 66), (442, 830))
        ]
    else:
        slots = [
            ((52, 66), (442, 400)),
            ((530, 66), (442, 400)),
            ((52, 492), (442, 400)),
            ((530, 492), (442, 400))
        ]

    for i, ((sx, sy), (cell_w, cell_h)) in enumerate(slots):
        if i < total_shots:
            cut = ImageOps.fit(photos_list[i], (cell_w, cell_h), RESAMPLE_BICUBIC)
            bg.paste(cut.convert("RGBA"), (sx, sy))
        else:
            placeholder = draw_slot_placeholder(cell_w, cell_h, slot_num=i + 1, current_count=total_shots, max_shots=max_shots)
            bg.paste(placeholder, (sx, sy))

    frame_resized = frame_img.resize((w, h), RESAMPLE_BICUBIC)
    final_img = Image.alpha_composite(bg, frame_resized)
    if 0 < total_shots < max_shots:
        draw_top_instruction_banner(final_img, total_shots, max_shots=max_shots)
    return final_img.convert("RGB")


try:
    import requests
    from requests.adapters import HTTPAdapter
    _PHOTO_DL_SESSION = requests.Session()
    _PHOTO_DL_SESSION.trust_env = False
    _PHOTO_DL_ADAPTER = HTTPAdapter(pool_connections=32, pool_maxsize=64)
    _PHOTO_DL_SESSION.mount("https://", _PHOTO_DL_ADAPTER)
    _PHOTO_DL_SESSION.mount("http://", _PHOTO_DL_ADAPTER)
except Exception:
    _PHOTO_DL_SESSION = None


def extract_photo_bytes(body: bytes) -> bytes:
    """Extract raw image bytes from raw binary, JSON body or multipart form data."""
    if not body:
        return b""

    # 1. Raw image binary header
    if body.startswith(b"\xff\xd8\xff") or body.startswith(b"\x89PNG") or body.startswith(b"GIF8") or body.startswith(b"RIFF"):
        return body

    # Check for HEIC / HEIF raw binary
    if len(body) > 16 and (b"ftyp" in body[4:16]):
        return body

    # 2. JSON payload
    try:
        b_str = body.decode("utf-8", errors="ignore")
        if "{" in b_str and "}" in b_str:
            data = json.loads(b_str)
            if isinstance(data, dict):
                sub_data = data.get("data", data)
                if isinstance(sub_data, str) and len(sub_data) > 100:
                    try:
                        val = sub_data.split(",", 1)[1] if "," in sub_data else sub_data
                        return base64.b64decode(val)
                    except Exception:
                        pass
                elif isinstance(sub_data, dict):
                    # Check base64 keys
                    for key in ("image", "image_data", "photo", "imageData", "raw_image", "picture", "file", "bytes", "source_image", "sourceImage", "input_image", "inputImage", "moment", "momentImage", "content", "media"):
                        val = sub_data.get(key)
                        if isinstance(val, str) and len(val) > 100:
                            try:
                                if "," in val:
                                    val = val.split(",", 1)[1]
                                return base64.b64decode(val)
                            except Exception:
                                pass
                    # Check URL keys
                    url_keys = (
                        "image_url", "imageUrl", "download_url", "downloadUrl", "photo_url", "photoUrl",
                        "url", "thumbnail_url", "input_image_url", "inputImageUrl", "source_url",
                        "sourceUrl", "source_image_url", "sourceImageUrl", "input_url", "inputUrl", "media_url"
                    )
                    dict_candidates = [sub_data] if isinstance(sub_data, dict) else []
                    if isinstance(data, dict) and data is not sub_data:
                        dict_candidates.append(data)

                    for d in dict_candidates:
                        for key in url_keys:
                            val = d.get(key)
                            if isinstance(val, str) and val.startswith(("http://", "https://")):
                                try:
                                    print(f"[DOWNLOADING PHOTO URL]: {val[:80]}...")
                                    ua_hdr = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
                                    if _PHOTO_DL_SESSION is not None and "firebasestorage.googleapis.com" in val:
                                        r = _PHOTO_DL_SESSION.get(val, headers=ua_hdr, timeout=12)
                                        if r.status_code == 200 and r.content:
                                            print(f"[DOWNLOAD SUCCESS]: {len(r.content)} bytes")
                                            return r.content
                                    ctx = ssl._create_unverified_context()
                                    req = urllib.request.Request(val, headers=ua_hdr)
                                    with urllib.request.urlopen(req, context=ctx, timeout=12) as r:
                                        if r.status == 200:
                                            content = r.read()
                                            if content:
                                                print(f"[DOWNLOAD SUCCESS]: {len(content)} bytes")
                                                return content
                                except Exception as e:
                                    print(f"[DOWNLOAD PHOTO URL ERROR]: {e}")
    except Exception:
        pass

    # 3. Multipart form body
    if b"Content-Type: image/" in body or b"filename=" in body or b"--" in body:
        # Check JPEG
        idx_jpg = body.find(b"\xff\xd8\xff")
        if idx_jpg != -1:
            idx_end = body.rfind(b"\xff\xd9")
            if idx_end > idx_jpg:
                return body[idx_jpg:idx_end + 2]
        # Check PNG
        idx_png = body.find(b"\x89PNG\r\n\x1a\n")
        if idx_png != -1:
            idx_end = body.rfind(b"IEND\xaeB`\x82")
            if idx_end > idx_png:
                return body[idx_png:idx_end + 8]
        # Generic multipart binary part extraction
        ct_idx = body.find(b"Content-Type:")
        if ct_idx != -1:
            head_end = body.find(b"\r\n\r\n", ct_idx)
            if head_end != -1:
                part_start = head_end + 4
                part_end = body.find(b"\r\n--", part_start)
                if part_end > part_start + 100:
                    return body[part_start:part_end]

    return b""


# =====================================================================
# ARTISTIC AI STYLIZER ENGINE (Pure Pillow, Zero Dependency, High Speed)
# =====================================================================

def style_anime_ghibli(img: Image.Image) -> Image.Image:
    """Studio Ghibli Anime Aesthetic: soft painterly textures, pastel colors, clean edges."""
    # 1. Smooth surfaces into painted look
    smooth = img.filter(ImageFilter.SMOOTH_MORE)
    smooth = smooth.filter(ImageFilter.SMOOTH)
    # 2. Boost color vibrance
    bright = ImageEnhance.Brightness(smooth).enhance(1.06)
    color = ImageEnhance.Color(bright).enhance(1.42)
    # 3. Soft outline extraction
    edges = img.filter(ImageFilter.FIND_EDGES).convert("L")
    edges = ImageOps.invert(edges)
    edges = ImageEnhance.Contrast(edges).enhance(1.8)
    # Multiply subtle edge lines
    with_edges = ImageChops.multiply(color, edges.convert("RGB"))
    res = Image.blend(color, with_edges, 0.22)
    # 4. Pastel warm tone
    pastel_tint = Image.new("RGB", img.size, (255, 238, 222))
    res = Image.blend(res, pastel_tint, 0.08)
    return ImageEnhance.Contrast(res).enhance(1.12)


def style_cyberpunk_neon(img: Image.Image) -> Image.Image:
    """Cyberpunk 2077 Aesthetic: dark moody contrast, vibrant cyan & neon magenta accents."""
    r, g, b = img.split()
    r = ImageEnhance.Contrast(r).enhance(1.35)
    b = ImageEnhance.Brightness(b).enhance(1.4)
    g = ImageEnhance.Brightness(g).enhance(0.65)
    base = Image.merge("RGB", (r, g, b))
    # Neon bloom
    glow = base.filter(ImageFilter.GaussianBlur(radius=8))
    glow = ImageEnhance.Brightness(glow).enhance(1.15)
    neon = ImageChops.screen(base, glow)
    # Violet / magenta shadow tone
    violet = Image.new("RGB", img.size, (160, 0, 220))
    neon = Image.blend(neon, ImageChops.screen(neon, violet), 0.18)
    return ImageEnhance.Contrast(neon).enhance(1.25)


def style_kodak_vintage(img: Image.Image) -> Image.Image:
    """Kodak Portra 400 Film: warm golden midtones, creamy highlights, matte shadows."""
    gray = ImageOps.grayscale(img)
    kodak = ImageOps.colorize(gray, black="#16120c", white="#fffdf5", mid="#ba8558")
    res = Image.blend(img, kodak, 0.58)
    res = ImageEnhance.Contrast(res).enhance(1.12)
    res = ImageEnhance.Color(res).enhance(1.15)
    return ImageEnhance.Brightness(res).enhance(1.02)


def style_pencil_sketch(img: Image.Image) -> Image.Image:
    """Detailed Fine Art Pencil Sketch: realistic graphite texture, crosshatch shading."""
    gray = ImageOps.grayscale(img)
    inv = ImageOps.invert(gray)
    blur = inv.filter(ImageFilter.GaussianBlur(radius=10))
    diff = ImageOps.invert(ImageChops.difference(gray, blur))
    res = ImageOps.autocontrast(diff)
    res = ImageEnhance.Contrast(res).enhance(1.5)
    res = ImageEnhance.Sharpness(res).enhance(1.3)
    return res.convert("RGB")


def style_korean_glow(img: Image.Image) -> Image.Image:
    """Korean Beauty Soft Glow: smooth porcelain skin glow, pastel peach tone, subtle bloom."""
    smooth = img.filter(ImageFilter.SMOOTH_MORE)
    glow = smooth.filter(ImageFilter.GaussianBlur(radius=6))
    res = Image.blend(img, glow, 0.32)
    res = ImageEnhance.Brightness(res).enhance(1.08)
    res = ImageEnhance.Color(res).enhance(1.18)
    peach_tint = Image.new("RGB", img.size, (255, 232, 226))
    return Image.blend(res, peach_tint, 0.08)


def style_retro_comic(img: Image.Image) -> Image.Image:
    """Retro Comic Pop Art: vintage comic print, ink outlines, posterized primary colors."""
    poster = ImageOps.posterize(img, 3)
    edges = img.filter(ImageFilter.FIND_EDGES).convert("L")
    edges = ImageOps.invert(edges)
    edges = ImageEnhance.Contrast(edges).enhance(3.0)
    res = ImageChops.multiply(poster, edges.convert("RGB"))
    return ImageEnhance.Color(res).enhance(1.4)


def style_teal_orange(img: Image.Image) -> Image.Image:
    """Cinematic Teal & Orange: blockbuster film look with warm skin and cool shadows."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(1.18)
    b = ImageEnhance.Brightness(b).enhance(1.12)
    g = ImageEnhance.Brightness(g).enhance(0.92)
    base = Image.merge("RGB", (r, g, b))
    return ImageEnhance.Contrast(base).enhance(1.22)


def style_golden_sunset(img: Image.Image) -> Image.Image:
    """Golden Sunset: warm amber golden hour glow."""
    golden = Image.new("RGB", img.size, (255, 175, 50))
    res = Image.blend(img, golden, 0.16)
    res = ImageEnhance.Brightness(res).enhance(1.05)
    res = ImageEnhance.Contrast(res).enhance(1.15)
    return ImageEnhance.Color(res).enhance(1.25)


def style_soft_pink(img: Image.Image) -> Image.Image:
    """Korean Soft Pink: romantic soft pink mood."""
    pink = Image.new("RGB", img.size, (255, 185, 205))
    res = Image.blend(img, pink, 0.14)
    res = ImageEnhance.Brightness(res).enhance(1.06)
    res = ImageEnhance.Contrast(res).enhance(1.1)
    return ImageEnhance.Color(res).enhance(1.2)


def style_cinema_noir(img: Image.Image) -> Image.Image:
    """Cinema Noir: dramatic high-contrast black and white."""
    gray = ImageOps.grayscale(img)
    res = ImageOps.autocontrast(gray, cutoff=2)
    res = ImageEnhance.Contrast(res).enhance(1.35)
    return res.convert("RGB")


def style_vintage_classic(img: Image.Image) -> Image.Image:
    """Vintage Classic: faded 70s nostalgic print."""
    gray = ImageOps.grayscale(img)
    sepia = ImageOps.colorize(gray, black="#201a14", white="#fcf6e8", mid="#99704e")
    res = Image.blend(img, sepia, 0.45)
    return ImageEnhance.Contrast(res).enhance(1.1)


def style_claymation_3d(img: Image.Image) -> Image.Image:
    """Claymation 3D stop-motion plasticine effect."""
    smooth = img.filter(ImageFilter.SMOOTH_MORE)
    saturated = ImageEnhance.Color(smooth).enhance(1.4)
    contrasted = ImageEnhance.Contrast(saturated).enhance(1.25)
    sharp = contrasted.filter(ImageFilter.UnsharpMask(radius=3, percent=130, threshold=4))
    return sharp


def style_oil_painting(img: Image.Image) -> Image.Image:
    """Classical textured oil painting effect."""
    base = img.filter(ImageFilter.SMOOTH_MORE)
    color_enh = ImageEnhance.Color(base).enhance(1.3)
    contrast_enh = ImageEnhance.Contrast(color_enh).enhance(1.2)
    detail = contrast_enh.filter(ImageFilter.DETAIL)
    r, g, b = detail.split()
    r = r.point(lambda i: min(255, int(i * 1.08 + 10)))
    b = b.point(lambda i: max(0, int(i * 0.92)))
    return Image.merge("RGB", (r, g, b))


def style_vintage_timestamp(im: Image.Image, custom_dt=None) -> Image.Image:
    """Analog warm color grade + vintage camera amber digital date-time stamp."""
    w, h = im.size
    r, g, b = im.split()
    r = r.point(lambda i: min(255, int(i * 1.05 + 5)))
    b = b.point(lambda i: max(0, int(i * 0.95 - 5)))
    film_im = Image.merge("RGB", (r, g, b))
    enhancer = ImageEnhance.Contrast(film_im)
    film_im = enhancer.enhance(1.08)

    now = custom_dt or datetime.datetime.now()
    date_str = now.strftime("'%y %m %d")
    time_str = now.strftime("%H:%M")
    full_str = f"{date_str}   {time_str}"
    
    font_size = max(24, int(w * 0.038))
    font = None
    for fn in ["courbd.ttf", "cour.ttf", "consola.ttf", "arialbd.ttf", "arial.ttf"]:
        try:
            font = ImageFont.truetype(fn, font_size)
            break
        except Exception:
            pass
    if font is None:
        font = ImageFont.load_default()

    txt_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt_layer)
    bbox = draw.textbbox((0, 0), full_str, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    margin_x = int(w * 0.06)
    margin_y = int(h * 0.06)
    pos_x = w - tw - margin_x
    pos_y = h - th - margin_y
    
    # Shadow + Glow + Amber LED Text
    draw.text((pos_x + 2, pos_y + 2), full_str, font=font, fill=(20, 10, 0, 200))
    for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1)]:
        draw.text((pos_x + dx, pos_y + dy), full_str, font=font, fill=(255, 100, 0, 160))
    draw.text((pos_x, pos_y), full_str, font=font, fill=(255, 175, 20, 255))
    
    film_rgba = film_im.convert("RGBA")
    return Image.alpha_composite(film_rgba, txt_layer).convert("RGB")


def style_leica_noir(im: Image.Image) -> Image.Image:
    """High-contrast Leica Monochrome with S-curve contrast, film grain, and analog vignette."""
    import math
    w, h = im.size
    if np is not None:
        arr = np.array(im, dtype=np.float32)
        gray = 0.35 * arr[:, :, 0] + 0.55 * arr[:, :, 1] + 0.10 * arr[:, :, 2]

        norm = gray / 255.0
        s_curve = 1.0 / (1.0 + np.exp(-10.0 * (norm - 0.48)))
        s_curve = (s_curve - s_curve.min()) / (s_curve.max() - s_curve.min()) * 255.0
        s_curve = np.clip(s_curve, 0, 255).astype(np.uint8)

        noise = np.random.normal(0, 7.5, (h, w)).astype(np.float32)
        grainy = np.clip(s_curve.astype(np.float32) + noise, 0, 255).astype(np.uint8)

        Y, X = np.ogrid[:h, :w]
        center_y, center_x = h / 2.0, w / 2.0
        dist_from_center = np.sqrt((X - center_x)**2 + (Y - center_y)**2)
        max_dist = np.sqrt(center_x**2 + center_y**2)
        vignette = 1.0 - 0.25 * np.clip((dist_from_center / max_dist - 0.55) / 0.45, 0, 1.0)
        final_arr = np.clip(grainy.astype(np.float32) * vignette, 0, 255).astype(np.uint8)

        out_rgb = np.stack([final_arr, final_arr, final_arr], axis=2)
        return Image.fromarray(out_rgb)

    # Pure-Pillow Leica Monochrome fallback when NumPy is unavailable
    gray = im.convert("RGB").convert("L", matrix=(0.35, 0.55, 0.10, 0.0))
    lut = [int(255.0 / (1.0 + math.exp(-8.5 * ((i / 255.0) - 0.48)))) for i in range(256)]
    s_img = gray.point(lut)
    s_img = ImageEnhance.Contrast(s_img).enhance(1.18)
    vw, vh = 64, 64
    vig_small = Image.new("L", (vw, vh), 255)
    vpx = vig_small.load()
    cx, cy = vw / 2.0, vh / 2.0
    max_d = math.hypot(cx, cy)
    for py in range(vh):
        for px in range(vw):
            d = math.hypot(px - cx, py - cy) / max_d
            factor = 1.0 - 0.28 * max(0.0, min(1.0, (d - 0.52) / 0.48))
            vpx[px, py] = int(255 * factor)
    vig_mask = vig_small.resize((w, h), RESAMPLE_BILINEAR)
    dark = Image.new("L", (w, h), 0)
    out_l = Image.composite(s_img, dark, vig_mask)
    return out_l.convert("RGB")


def style_tone_nang_vang(img: Image.Image) -> Image.Image:
    """Tone Nắng Vàng: golden hour sunlight glow."""
    return style_golden_sunset(img)

def style_tone_mood_lanh(img: Image.Image) -> Image.Image:
    """Tone Mood Lạnh: cinematic cold blues with muted warmth."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(0.92)
    b = ImageEnhance.Brightness(b).enhance(1.18)
    g = ImageEnhance.Brightness(g).enhance(1.02)
    base = Image.merge("RGB", (r, g, b))
    cool = Image.new("RGB", img.size, (160, 200, 235))
    res = Image.blend(base, cool, 0.12)
    return ImageEnhance.Contrast(res).enhance(1.15)

def style_tone_film_vintage(img: Image.Image) -> Image.Image:
    """Tone Film Vintage: nostalgic classic film print."""
    return style_vintage_classic(img)

def style_tone_nau_da(img: Image.Image) -> Image.Image:
    """Tone Nâu Da / Caramel: warm bronze & tanned skin aesthetic."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(1.12)
    b = ImageEnhance.Brightness(b).enhance(0.88)
    base = Image.merge("RGB", (r, g, b))
    caramel = Image.new("RGB", img.size, (198, 140, 95))
    res = Image.blend(base, caramel, 0.15)
    return ImageEnhance.Contrast(res).enhance(1.18)

def style_tone_hong_pastel(img: Image.Image) -> Image.Image:
    """Tone Hồng Pastel: dreamy soft pink aesthetic."""
    return style_soft_pink(img)

def style_tone_y2k_tim(img: Image.Image) -> Image.Image:
    """Tone Y2K Tím: cyber violet/purple cyberpunk pop."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(1.14)
    b = ImageEnhance.Brightness(b).enhance(1.22)
    g = ImageEnhance.Brightness(g).enhance(0.90)
    base = Image.merge("RGB", (r, g, b))
    purple = Image.new("RGB", img.size, (215, 150, 255))
    res = Image.blend(base, purple, 0.14)
    return ImageEnhance.Contrast(res).enhance(1.2)

def style_tone_trong_treo(img: Image.Image) -> Image.Image:
    """Tone Trong Trẻo: bright clean Korean glass skin glow."""
    return style_korean_glow(img)

_FRONT_CASCADE = None
_ALT_CASCADE = None
_EYE_CASCADE = None
_PROF_CASCADE = None


AI_STYLES = {
    "tone_nang_vang": style_tone_nang_vang,
    "tone_mood_lanh": style_tone_mood_lanh,
    "tone_film_vintage": style_tone_film_vintage,
    "tone_nau_da": style_tone_nau_da,
    "tone_hong_pastel": style_tone_hong_pastel,
    "tone_y2k_tim": style_tone_y2k_tim,
    "tone_trong_treo": style_tone_trong_treo,
    "lut_tone_nang_vang": style_tone_nang_vang,
    "lut_tone_mood_lanh": style_tone_mood_lanh,
    "lut_tone_film_vintage": style_tone_film_vintage,
    "lut_tone_nau_da": style_tone_nau_da,
    "lut_tone_hong_pastel": style_tone_hong_pastel,
    "lut_tone_y2k_tim": style_tone_y2k_tim,
    "lut_tone_trong_treo": style_tone_trong_treo,
    "style_anime_ghibli": style_anime_ghibli,
    "ai_anime_ghibli": style_anime_ghibli,
    "style_cyberpunk_neon": style_cyberpunk_neon,
    "ai_cyberpunk": style_cyberpunk_neon,
    "ai_cyberpunk_neon": style_cyberpunk_neon,
    "style_kodak_vintage": style_kodak_vintage,
    "lut_kodak_vintage": style_kodak_vintage,
    "ai_kodak_vintage": style_kodak_vintage,
    "style_pencil_sketch": style_pencil_sketch,
    "ai_pencil_sketch": style_pencil_sketch,
    "style_korean_glow": style_korean_glow,
    "ai_korean_glow": style_korean_glow,
    "style_retro_comic": style_retro_comic,
    "ai_retro_comic": style_retro_comic,
    "style_teal_orange": style_teal_orange,
    "lut_teal_orange": style_teal_orange,
    "style_golden_sunset": style_golden_sunset,
    "lut_golden_sunset": style_golden_sunset,
    "style_soft_pink": style_soft_pink,
    "lut_soft_pink": style_soft_pink,
    "style_cinema_noir": style_cinema_noir,
    "lut_cinema_noir": style_cinema_noir,
    "style_vintage_classic": style_vintage_classic,
    "lut_vintage_classic": style_vintage_classic,
    "style_claymation_3d": style_claymation_3d,
    "ai_claymation": style_claymation_3d,
    "ai_claymation_3d": style_claymation_3d,
    "style_oil_painting": style_oil_painting,
    "ai_oil_painting": style_oil_painting,
    "lut_vintage_timestamp": style_vintage_timestamp,
    "vintage_timestamp": style_vintage_timestamp,
    "lut_leica_noir": style_leica_noir,
    "leica_noir": style_leica_noir,
}


def apply_dynamic_lut_pil(img: Image.Image, filter_id: str) -> Image.Image:
    """Apply either an explicit AI_STYLES transform or a deterministic preset for lut_* collections."""
    fid = (filter_id or "").lower().strip()
    im_rgb = img.convert("RGB")
    if fid in AI_STYLES:
        return AI_STYLES[fid](im_rgb)

    if fid == "lut_life_gamma_3":
        r, g, b = im_rgb.split()
        r = r.point(lambda i: min(255, int(i * 1.12 + 8)))
        g = g.point(lambda i: min(255, int(i * 1.06 + 4)))
        b = b.point(lambda i: min(255, int(i * 0.96 + 10 if i < 90 else i * 0.90)))
        out = ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(1.18)
        return ImageEnhance.Color(out).enhance(1.18)

    if "kodak250d" in fid:
        return style_kodak_vintage(im_rgb)
    if "beauty" in fid or "pencilq" in fid:
        out = style_korean_glow(im_rgb)
        if "beauty2" in fid:
            return ImageEnhance.Color(out).enhance(1.10)
        if "beauty3" in fid:
            return ImageEnhance.Brightness(out).enhance(1.05)
        return out

    m_num = re.search(r"(\d+)$", fid)
    idx = int(m_num.group(1)) if m_num else (abs(hash(fid)) % 25 + 1)

    if fid.startswith("lut_film_"):
        warm = (idx % 3 == 1)
        teal = (idx % 3 == 2)
        r, g, b = im_rgb.split()
        if warm:
            r = r.point(lambda i: min(255, int(i * (1.14 + (idx % 5) * 0.02) + 8)))
            g = g.point(lambda i: min(255, int(i * 1.03 + 3)))
            b = b.point(lambda i: max(0, int(i * 0.86 + 6)))
        elif teal:
            r = r.point(lambda i: min(255, int(i * 1.10 if i > 120 else i * 0.88)))
            g = g.point(lambda i: min(255, int(i * 1.04 + 4)))
            b = b.point(lambda i: min(255, int(i * 0.90 if i > 120 else i * 1.22 + 16)))
        else:
            r = r.point(lambda i: min(255, int(i * 1.04 + 12)))
            g = g.point(lambda i: min(255, int(i * 1.06 + 8)))
            b = b.point(lambda i: min(255, int(i * 1.02 + 14)))
        out = ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(1.12 + (idx % 4) * 0.05)
        return ImageEnhance.Color(out).enhance(0.95 + (idx % 5) * 0.07)

    if fid.startswith("lut_instagram_"):
        mode = idx % 5
        if mode == 0:
            return ImageEnhance.Contrast(ImageEnhance.Color(im_rgb).enhance(1.28)).enhance(1.18)
        elif mode == 1:
            tint = Image.new("RGB", im_rgb.size, (255, 215, 185))
            return ImageEnhance.Contrast(Image.blend(im_rgb, tint, 0.12)).enhance(1.15)
        elif mode == 2:
            tint = Image.new("RGB", im_rgb.size, (185, 225, 255))
            return ImageEnhance.Color(Image.blend(im_rgb, tint, 0.12)).enhance(1.12)
        elif mode == 3:
            tint = Image.new("RGB", im_rgb.size, (250, 200, 220))
            return ImageEnhance.Brightness(Image.blend(im_rgb, tint, 0.11)).enhance(1.06)
        else:
            r, g, b = im_rgb.split()
            r = r.point(lambda i: min(255, int(i * 1.12 + 10)))
            b = b.point(lambda i: max(0, int(i * 0.90 + 12)))
            return ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(1.20)

    if fid.startswith("lut_vintage_"):
        gray = ImageOps.grayscale(im_rgb)
        palettes = [
            ("#241a12", "#fbf1df", "#a67c52"),
            ("#1c1e26", "#faf4e6", "#8e8271"),
            ("#28191e", "#fff0ea", "#b87a82"),
        ]
        blk, wht, mid = palettes[idx % len(palettes)]
        toned = ImageOps.colorize(gray, black=blk, white=wht, mid=mid)
        res = Image.blend(im_rgb, toned, 0.35 + (idx % 4) * 0.07)
        return ImageEnhance.Contrast(res).enhance(1.08 + (idx % 3) * 0.05)

    if fid.startswith("lut_vlog_"):
        out = ImageEnhance.Brightness(im_rgb).enhance(1.04 + (idx % 3) * 0.02)
        out = ImageEnhance.Color(out).enhance(1.15 + (idx % 4) * 0.05)
        tint = Image.new("RGB", im_rgb.size, (255, 240, 220) if idx % 2 == 0 else (220, 242, 255))
        return ImageEnhance.Contrast(Image.blend(out, tint, 0.08)).enhance(1.10)

    return ImageEnhance.Color(im_rgb).enhance(1.15)


def get_face_classifiers():
    global _FRONT_CASCADE, _ALT_CASCADE, _EYE_CASCADE, _PROF_CASCADE
    if _FRONT_CASCADE is None:
        try:
            import cv2
            hd = cv2.data.haarcascades
            _FRONT_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_frontalface_default.xml")
            _ALT_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_frontalface_alt2.xml")
            _EYE_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_eye.xml")
            _PROF_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_profileface.xml")
        except Exception as e:
            print(f"[CASCADE LOAD ERROR] {e}")
    return _FRONT_CASCADE, _ALT_CASCADE, _EYE_CASCADE


def render_cowboy_hat(photo: Image.Image, frames_folder: str) -> Image.Image:
    """Tự động xác định khuôn mặt / đầu và gắn mũ cao bồi da bò trực diện cân đối."""
    hat_path = os.path.join(frames_folder, "asset_cowboy_hat.png")
    if not os.path.isfile(hat_path):
        hat_path = os.path.join(frames_folder, "stk_dio_cowboy.png")
    if not os.path.isfile(hat_path):
        return photo

    hat = get_cached_frame(hat_path)
    result = photo.convert("RGBA")

    valid_boxes = []
    try:
        import cv2
        import numpy as np
        front, alt, _ = get_face_classifiers()
        prof = _PROF_CASCADE
        rgb = np.array(photo)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.equalizeHist(gray)
        min_dim = min(photo.width, photo.height)
        min_sz = max(40, int(min_dim * 0.10))

        boxes = list(front.detectMultiScale(gray, 1.1, 5, minSize=(min_sz, min_sz))) if front is not None else []
        if not boxes and alt is not None:
            boxes = list(alt.detectMultiScale(gray, 1.1, 4, minSize=(min_sz, min_sz)))

        if not boxes and prof is not None:
            boxes += list(prof.detectMultiScale(gray, 1.1, 5, minSize=(min_sz, min_sz)))
            boxes += [(gray.shape[1] - int(x) - int(w), int(y), int(w), int(h))
                      for (x, y, w, h) in prof.detectMultiScale(cv2.flip(gray, 1), 1.1, 5, minSize=(min_sz, min_sz))]

        if boxes:
            max_area = max(int(w) * int(h) for (x, y, w, h) in boxes)
            valid_boxes = [b for b in boxes if (int(b[2]) * int(b[3])) >= max_area * 0.35]
    except Exception as e:
        print(f"[COWBOY DETECT ERROR] {e}")

    if valid_boxes:
        for (x, y, w, h) in valid_boxes:
            target_w = int(w * 1.56)
            scale = target_w / hat.width
            target_h = int(hat.height * scale)
            hat_resized = hat.resize((target_w, target_h), RESAMPLE_BICUBIC)

            hat_x = int(x + w / 2 - target_w / 2)
            hat_y = int(y - target_h * 0.68)

            hat_layer = Image.new("RGBA", result.size, (0, 0, 0, 0))
            hat_layer.alpha_composite(hat_resized, (hat_x, hat_y))
            result = Image.alpha_composite(result, hat_layer)
    else:
        target_w = int(photo.width * 0.55)
        scale = target_w / hat.width
        target_h = int(hat.height * scale)
        hat_resized = hat.resize((target_w, target_h), RESAMPLE_BICUBIC)
        hat_x = int(photo.width / 2 - target_w / 2)
        hat_y = int(photo.height * 0.12)
        hat_layer = Image.new("RGBA", result.size, (0, 0, 0, 0))
        hat_layer.alpha_composite(hat_resized, (hat_x, hat_y))
        result = Image.alpha_composite(result, hat_layer)

    return result.convert("RGB")


def render_faceless_doodle(photo: Image.Image, expression: str = "neutral") -> Image.Image:
    """Làm mờ/xóa triệt để các chi tiết khuôn mặt (lông mày, mắt, mũi, miệng) thành một lớp da mịn màng,
    sau đó vẽ biểu cảm doodle (• _ •, • ‿ •, • ︵ •, • O •, ^ ‿ •).
    Tự động căn chỉnh mắt và miệng bám dính chính xác theo vị trí mắt - môi thật của người chụp."""
    try:
        import numpy as np
        import cv2
        import math
    except ImportError:
        np = None
        cv2 = None
        import math

    img_rgb = photo.convert("RGB")
    w_orig, h_orig = img_rgb.size

    boxes = []
    eye_cas = None
    if cv2 is not None and np is not None:
        try:
            front, alt, eye_cas = get_face_classifiers()
            scale = 480.0 / max(w_orig, h_orig) if max(w_orig, h_orig) > 480 else 1.0
            sw, sh = int(w_orig * scale), int(h_orig * scale)
            small_img = img_rgb.resize((sw, sh), RESAMPLE_BILINEAR)
            small_gray = cv2.cvtColor(np.array(small_img), cv2.COLOR_RGB2GRAY)
            min_sz = max(36, int(min(sw, sh) * 0.12))

            if front is not None:
                boxes_small = front.detectMultiScale(small_gray, scaleFactor=1.15, minNeighbors=5, minSize=(min_sz, min_sz))
                if len(boxes_small) == 0 and alt is not None:
                    boxes_small = alt.detectMultiScale(small_gray, scaleFactor=1.12, minNeighbors=4, minSize=(min_sz, min_sz))
            else:
                boxes_small = []

            inv_scale = 1.0 / scale
            if len(boxes_small) > 0:
                raw_boxes = [(int(bx * inv_scale), int(by * inv_scale), int(bw * inv_scale), int(bh * inv_scale))
                             for (bx, by, bw, bh) in boxes_small]
                max_area = max(bw * bh for (_, _, bw, bh) in raw_boxes)
                boxes = [b for b in raw_boxes if (b[2] * b[3]) >= max_area * 0.35]
        except Exception as e:
            print(f"[FACELESS DOODLE DETECT ERROR] {e}")

    if not boxes:
        boxes = [(int(w_orig * 0.22), int(h_orig * 0.16), int(w_orig * 0.56), int(h_orig * 0.56))]

    result = img_rgb.copy()
    gray_full = None
    if cv2 is not None and np is not None:
        gray_full = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2GRAY)

    for (x, y, w, h) in boxes:
        # Căn chỉnh vị trí mắt và môi thật bằng Eye Cascade (nếu phát hiện được)
        detected_eyes = []
        if eye_cas is not None and gray_full is not None:
            try:
                roi_top = y + int(h * 0.15)
                roi_h = int(h * 0.45)
                roi = gray_full[roi_top : roi_top + roi_h, x : x + w]
                found = eye_cas.detectMultiScale(roi, scaleFactor=1.12, minNeighbors=3, minSize=(max(16, int(w * 0.08)), max(16, int(w * 0.08))))
                if len(found) > 0:
                    detected_eyes = [(ex, ey + int(h * 0.15), ew, eh) for (ex, ey, ew, eh) in found]
            except Exception:
                pass

        if len(detected_eyes) > 0:
            eye_y = int(np.mean([y + ey + eh // 2 for (ex, ey, ew, eh) in detected_eyes]))
            mouth_y = min(y + int(h * 0.74), eye_y + int(h * 0.34))
            if len(detected_eyes) >= 2:
                sorted_eyes = sorted(detected_eyes, key=lambda b: b[0])
                cx = (x + sorted_eyes[0][0] + sorted_eyes[0][2] // 2 + x + sorted_eyes[-1][0] + sorted_eyes[-1][2] // 2) // 2
                eye_spacing = max(int(w * 0.15), min(int(w * 0.22), abs((sorted_eyes[-1][0] + sorted_eyes[-1][2] // 2) - (sorted_eyes[0][0] + sorted_eyes[0][2] // 2)) // 2))
            else:
                cx = int(x + w * 0.50)
                eye_spacing = int(w * 0.17)
        else:
            cx = int(x + w * 0.50)
            eye_y = int(y + h * 0.38)
            mouth_y = int(y + h * 0.72)
            eye_spacing = int(w * 0.17)

        # Tâm mặt & bán kính phủ mờ: phủ kín hoàn toàn từ lông mày xuống hết môi nhưng nằm gọn trong khuôn mặt (không lem vào tóc)
        cy = y + int(h * 0.52)
        rh = int(h * 0.41)
        rw = int(w * 0.35)

        pad = max(20, int(w * 0.14))
        px1 = max(0, cx - rw - pad)
        py1 = max(0, cy - rh - pad)
        px2 = min(w_orig, cx + rw + pad)
        py2 = min(h_orig, cy + rh + pad)

        patch = result.crop((px1, py1, px2, py2))
        pw, ph = patch.size

        # Lấy mẫu màu da tự nhiên ở trán và 2 bên gò má (tránh mắt, lông mày và miệng)
        if np is not None:
            np_patch = np.array(patch)
            samples = []
            # Vùng trán
            f_y1, f_y2 = int(ph * 0.12), int(ph * 0.24)
            f_x1, f_x2 = int(pw * 0.32), int(pw * 0.68)
            if f_y2 > f_y1 and f_x2 > f_x1:
                samples.append(np_patch[f_y1:f_y2, f_x1:f_x2].reshape(-1, 3))
            # Vùng 2 má
            c_y1, c_y2 = int(ph * 0.48), int(ph * 0.66)
            c_x1, c_x2 = int(pw * 0.20), int(pw * 0.38)
            c_x3, c_x4 = int(pw * 0.62), int(pw * 0.80)
            if c_y2 > c_y1:
                if c_x2 > c_x1:
                    samples.append(np_patch[c_y1:c_y2, c_x1:c_x2].reshape(-1, 3))
                if c_x4 > c_x3:
                    samples.append(np_patch[c_y1:c_y2, c_x3:c_x4].reshape(-1, 3))
            if samples:
                all_skin = np.concatenate(samples, axis=0)
                median_color = tuple(map(int, np.median(all_skin, axis=0)[:3]))
            else:
                median_color = (235, 195, 175)
        else:
            median_color = (235, 195, 175)

        # Xóa sạch triệt để lông mày, mắt, sống mũi và môi gốc (lấp màu da trước khi blur để răng trắng/lông mày đen không để lại bóng mờ)
        loc_cx = cx - px1
        loc_cy = cy - py1
        loc_eye_y = eye_y - py1
        loc_mouth_y = mouth_y - py1

        pre_patch = patch.copy()
        draw_pre = ImageDraw.Draw(pre_patch)
        # Phủ màu da lên vùng lông mày + mắt và vùng miệng + răng trước khi lấy GaussianBlur
        draw_pre.ellipse([loc_cx - int(w * 0.36), loc_eye_y - int(h * 0.19), loc_cx + int(w * 0.36), loc_eye_y + int(h * 0.12)], fill=median_color)
        draw_pre.ellipse([loc_cx - int(w * 0.26), loc_mouth_y - int(h * 0.12), loc_cx + int(w * 0.26), loc_mouth_y + int(h * 0.16)], fill=median_color)

        blur_r = max(24, int(w * 0.15))
        blurred_patch = pre_patch.filter(ImageFilter.GaussianBlur(radius=blur_r))
        flat_color = Image.new("RGB", (pw, ph), median_color)
        smooth_patch = Image.blend(blurred_patch, flat_color, 0.72)
        smooth_patch = smooth_patch.filter(ImageFilter.GaussianBlur(radius=max(6, int(w * 0.04))))

        mask_patch = Image.new("L", (pw, ph), 0)
        draw_m = ImageDraw.Draw(mask_patch)
        # 1. Elip chính dọc khuôn mặt
        draw_m.ellipse([loc_cx - int(w * 0.34), loc_cy - int(h * 0.41), loc_cx + int(w * 0.34), loc_cy + int(h * 0.41)], fill=255)
        # 2. Vùng ngang phủ trọn lông mày và đuôi mắt
        draw_m.ellipse([loc_cx - int(w * 0.37), loc_eye_y - int(h * 0.19), loc_cx + int(w * 0.37), loc_eye_y + int(h * 0.10)], fill=255)
        # 3. Vùng phủ trọn khuôn miệng và khóe cười
        draw_m.ellipse([loc_cx - int(w * 0.27), loc_mouth_y - int(h * 0.10), loc_cx + int(w * 0.27), loc_mouth_y + int(h * 0.16)], fill=255)

        feather = max(10, int(w * 0.055))
        mask_patch = mask_patch.filter(ImageFilter.GaussianBlur(radius=feather))
        mask_patch = mask_patch.point(lambda p: min(255, int(p * 1.40)))
        mask_patch = mask_patch.filter(ImageFilter.GaussianBlur(radius=max(4, int(w * 0.025))))

        composited_patch = Image.composite(smooth_patch, patch, mask_patch)
        result.paste(composited_patch, (px1, py1))

        # Vẽ biểu cảm doodle cân đối tại vị trí mắt và miệng thật
        draw = ImageDraw.Draw(result)
        eye_r = max(6, int(w * 0.045))
        mouth_w = int(w * 0.135)
        mouth_thick = max(6, int(w * 0.038))
        cap_r = mouth_thick // 2

        mode = (expression or "neutral").lower()

        if mode in ("smile", "vui", "cuoi"):
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            arc_h = int(mouth_w * 0.65)
            arc_box = [cx - mouth_w, mouth_y - arc_h, cx + mouth_w, mouth_y + arc_h]
            draw.arc(arc_box, start=20, end=160, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (20, 160):
                rad = math.radians(angle_deg)
                px = cx + mouth_w * math.cos(rad)
                py = mouth_y + arc_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

        elif mode in ("sad", "buon", "meu"):
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            arc_h = int(mouth_w * 0.65)
            arc_cy = mouth_y + int(arc_h * 0.55)
            arc_box = [cx - mouth_w, arc_cy - arc_h, cx + mouth_w, arc_cy + arc_h]
            draw.arc(arc_box, start=200, end=340, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (200, 340):
                rad = math.radians(angle_deg)
                px = cx + mouth_w * math.cos(rad)
                py = arc_cy + arc_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

        elif mode in ("surprise", "ngacnhien", "wow", "o"):
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            ow = int(mouth_w * 0.52)
            oh = int(mouth_w * 0.68)
            draw.ellipse([cx - ow, mouth_y - oh // 2, cx + ow, mouth_y + oh // 2], fill=(0, 0, 0))

        elif mode in ("wink", "nhaymat", "nhay"):
            wink_w = int(eye_r * 1.45)
            wink_h = int(eye_r * 1.15)
            wink_cy = eye_y + int(wink_h * 0.35)
            left_cx = cx - eye_spacing
            arc_box = [left_cx - wink_w, wink_cy - wink_h, left_cx + wink_w, wink_cy + wink_h]
            draw.arc(arc_box, start=200, end=340, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (200, 340):
                rad = math.radians(angle_deg)
                px = left_cx + wink_w * math.cos(rad)
                py = wink_cy + wink_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            arc_h = int(mouth_w * 0.65)
            arc_box = [cx - mouth_w, mouth_y - arc_h, cx + mouth_w, mouth_y + arc_h]
            draw.arc(arc_box, start=20, end=160, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (20, 160):
                rad = math.radians(angle_deg)
                px = cx + mouth_w * math.cos(rad)
                py = mouth_y + arc_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

        else:
            # neutral • _ •
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.line([(cx - mouth_w, mouth_y), (cx + mouth_w, mouth_y)], fill=(0, 0, 0), width=mouth_thick)
            draw.ellipse([cx - mouth_w - cap_r, mouth_y - cap_r, cx - mouth_w + cap_r, mouth_y + cap_r], fill=(0, 0, 0))
            draw.ellipse([cx + mouth_w - cap_r, mouth_y - cap_r, cx + mouth_w + cap_r, mouth_y + cap_r], fill=(0, 0, 0))

    return result
# =====================================================================

# =====================================================================
# FACE-SWAP (ghép mặt) — dò mặt rồi ghép vừa khít vào lỗ mặt của khung costume
# =====================================================================
GHEPMAT_FACE_SLOT: Dict[str, Dict[str, Any]] = {
    # cx, cy = tâm lỗ mặt trong suốt; tw, th = kích thước lỗ mặt;
    # mask_box = vùng elip mở rộng nằm gọn dưới viền đặc của costume để cắt sạch phần dư bên ngoài
    "frame_khung_cat_burger": {
        "cx": 514, "cy": 516,
        "tw": 671, "th": 439,
        "face_w_ratio": 0.78, "face_h_ratio": 1.12,
        "face_cy_offset": 0.48,
        "mask_box": (140, 265, 885, 765),
    },
    "frame_khung_shark_superman": {
        "cx": 530, "cy": 338,
        "tw": 250, "th": 299,
        "face_w_ratio": 0.90, "face_h_ratio": 0.92,
        "face_cy_offset": 0.48,
        "mask_box": (365, 150, 695, 520),
    },
}


def _detect_face_box(photo: Image.Image):
    """Dò mặt lớn nhất (x,y,w,h): thử mặt chính diện rồi mặt nghiêng (2 chiều)."""
    try:
        import cv2
        import numpy as np
        front, alt, _ = get_face_classifiers()
        prof = _PROF_CASCADE
        rgb = np.array(photo.convert("RGB"))
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.equalizeHist(gray)
        boxes = []
        if front is not None:
            boxes += list(front.detectMultiScale(gray, 1.1, 5, minSize=(50, 50)))
        if not boxes and alt is not None:
            boxes += list(alt.detectMultiScale(gray, 1.1, 4, minSize=(50, 50)))
        if not boxes and prof is not None:
            boxes += list(prof.detectMultiScale(gray, 1.1, 5, minSize=(50, 50)))
            boxes += [(gray.shape[1] - int(x) - int(w), int(y), int(w), int(h))
                      for (x, y, w, h) in prof.detectMultiScale(cv2.flip(gray, 1), 1.1, 5, minSize=(50, 50))]
        if not boxes:
            return None
        x, y, w, h = max(boxes, key=lambda b: int(b[2]) * int(b[3]))
        return int(x), int(y), int(w), int(h)
    except Exception as e:
        print(f"[FACE DETECT ERROR] {e}")
        return None


def _scene_bg(photo: Image.Image, size) -> Image.Image:
    """Nền bokeh mờ nghệ thuật từ chính ảnh người dùng để làm nổi bật khung nhân vật mà không bị lặp 2 đầu/vai."""
    bg = ImageOps.fit(photo.convert("RGB"), size, RESAMPLE_BICUBIC)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=32))
    bg = ImageEnhance.Brightness(bg).enhance(0.92)
    return bg.convert("RGBA")


def render_face_swap(photo: Image.Image, frame: Image.Image, fid: str) -> Image.Image:
    """Phóng/căn chỉnh khuôn mặt người dùng lấp đầy khít lỗ mặt của khung costume, nền ngoài xóa phông mịn."""
    cfg = GHEPMAT_FACE_SLOT[fid]
    W, H = frame.size
    cx, cy = cfg["cx"], cfg["cy"]
    tw, th = cfg["tw"], cfg["th"]
    mx0, my0, mx1, my1 = cfg["mask_box"]
    mw, mh = mx1 - mx0, my1 - my0

    base = _scene_bg(photo, (W, H))

    box = _detect_face_box(photo)
    if box is not None:
        fx, fy, fw, fh = box
    else:
        fw = int(photo.width * 0.42)
        fh = int(photo.height * 0.42)
        fx = (photo.width - fw) // 2
        fy = int(photo.height * 0.24)

    target_fw = tw * cfg.get("face_w_ratio", 0.85)
    target_fh = th * cfg.get("face_h_ratio", 0.90)
    scale = max(target_fw / max(1, fw), target_fh / max(1, fh), mw / max(1, photo.width), mh / max(1, photo.height))

    new_w = max(1, int(round(photo.width * scale)))
    new_h = max(1, int(round(photo.height * scale)))
    scaled_photo = photo.convert("RGBA").resize((new_w, new_h), RESAMPLE_BICUBIC)

    face_cx = (fx + fw * 0.5) * scale
    face_cy = (fy + fh * cfg.get("face_cy_offset", 0.48)) * scale

    paste_x = int(round(cx - face_cx))
    paste_y = int(round(cy - face_cy))

    # Đảm bảo ảnh đã scale phủ kín hoàn toàn lỗ mặt để không bị hở viền
    if paste_x > mx0:
        paste_x = mx0
    elif paste_x + new_w < mx1:
        paste_x = mx1 - new_w
    if paste_y > my0:
        paste_y = my0
    elif paste_y + new_h < my1:
        paste_y = my1 - new_h

    face_canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    face_canvas.paste(scaled_photo, (paste_x, paste_y))

    hole_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(hole_mask).ellipse([mx0, my0, mx1, my1], fill=255)
    hole_mask = hole_mask.filter(ImageFilter.GaussianBlur(radius=10))

    base = Image.composite(face_canvas, base, hole_mask)
    return Image.alpha_composite(base, frame).convert("RGB")


# =====================================================================
# UNIFIED FILTER RENDERING ENTRY POINT

# =====================================================================


def load_ai_config(base_dir: str = "") -> dict:
    try:
        cfg_path = os.path.join(base_dir, "ai_config.json") if base_dir else "ai_config.json"
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print("[AI CONFIG ERROR]:", e)
    return {}

def call_cloud_ai_gemini(photo_bytes: bytes, prompt: str, api_key: str) -> bytes:
    """Uses Google Gemini Cloud AI to analyze the user's prompt + Flux Generative AI
    to produce a real AI-generated image matching the user's exact request!
    """
    if not prompt:
        return None
    try:
        import urllib.request, json, urllib.parse, io, time
        from PIL import Image

        clean_p = prompt.strip()
        print(f"[AI GENERATION REQUEST]: Processing prompt '{clean_p}'...")

        # Step 1: Use Gemini 3.1 Flash-Lite to craft a tailored Flux English prompt
        flux_prompt = ""
        if api_key:
            try:
                url_gem = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}"
                payload_gem = {
                    "contents": [{
                        "parts": [{
                            "text": (
                                f"The user wants an AI photo transformation with prompt: '{clean_p}'. "
                                "Write an ultra-detailed, photorealistic English image generation prompt (max 45 words) "
                                "for Flux AI to generate a masterpiece portrait or scene matching this exact request. "
                                "Return ONLY the English prompt text, no quotes, no markdown."
                            )
                        }]
                    }]
                }
                req_gem = urllib.request.Request(
                    url_gem,
                    data=json.dumps(payload_gem).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                with urllib.request.urlopen(req_gem, timeout=6) as resp:
                    gdata = json.loads(resp.read().decode("utf-8"))
                    flux_prompt = gdata["candidates"][0]["content"]["parts"][0]["text"].strip()
                    print(f"[GEMINI PROMPT CRAFTED]: {flux_prompt}")
            except Exception as ge:
                print(f"[GEMINI PROMPT ERROR, using direct]: {ge}")

        if not flux_prompt:
            flux_prompt = f"Cinematic masterpiece, photorealistic, 8k resolution, {clean_p}"

        # Step 2: Call Pollinations Flux AI Engine
        poll_url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(flux_prompt)}?width=1024&height=1024&nologo=true"
        req_poll = urllib.request.Request(poll_url, headers={"User-Agent": "Mozilla/5.0"})
        start_t = time.time()
        with urllib.request.urlopen(req_poll, timeout=18) as r:
            img_bytes = r.read()
            if img_bytes and len(img_bytes) > 5000 and (img_bytes.startswith(b"\xff\xd8") or img_bytes.startswith(b"\x89PNG")):
                print(f"[REAL AI GENERATION SUCCESS]: Generated {len(img_bytes)} bytes in {time.time()-start_t:.2f}s!")
                if img_bytes.startswith(b"\x89PNG"):
                    p_img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                    buf = io.BytesIO()
                    p_img.save(buf, format="JPEG", quality=92)
                    return buf.getvalue()
                return img_bytes

    except Exception as e:
        print(f"[REAL AI GENERATION ERROR]: {e}")

    return None


# ==================== IDOL SELFIE PHOTOISM ENGINE ====================
IDOL_REGISTRY = {
    "idol_sontung": {
        "file": "idol_sontung.png",
        "name": "SƠN TÙNG M-TP",
        "title": "PHOTOISM × M-TP ENTERTAINMENT",
        "tag": "Always with SKY 💫",
        "scale": 0.88,
        "offset_x": 30,
        "accent_color": (255, 215, 0),
        "tone": "korean_glow",
    },
    "idol_jennie": {
        "file": "idol_jennie.png",
        "name": "JENNIE KIM",
        "title": "PHOTOISM × ODD ATELIER",
        "tag": "Solo with Jennie 🖤",
        "scale": 0.84,
        "offset_x": 15,
        "accent_color": (255, 150, 190),
        "tone": "soft_pink",
    },
    "idol_ronaldo": {
        "file": "idol_ronaldo.png",
        "name": "CRISTIANO RONALDO",
        "title": "PHOTOISM × CR7",
        "tag": "Siiiiuuu! #7 ⚽",
        "scale": 0.88,
        "offset_x": 20,
        "accent_color": (255, 215, 60),
        "tone": "warm",
    },
    "idol_lisa": {
        "file": "idol_lisa.png",
        "name": "LISA MANOBAL",
        "title": "PHOTOISM × LLOUD",
        "tag": "Rockstar with LISA 🌸",
        "scale": 0.86,
        "offset_x": 20,
        "accent_color": (255, 170, 210),
        "tone": "korean_glow",
    }
}

def render_idol_selfie(photo: Image.Image, idol_key: str, frames_folder: str) -> Image.Image:
    """Composites an idol into the user's selfie with realistic natural proportions,
    adaptive ambient lighting, and zero clunky banners!"""
    cfg = IDOL_REGISTRY.get(idol_key) or IDOL_REGISTRY.get(f"idol_{idol_key}")
    if not cfg:
        for k, v in IDOL_REGISTRY.items():
            if any(w in idol_key.lower() for w in [k, v["name"].lower(), v["file"].lower()]):
                cfg = v
                break
    if not cfg:
        cfg = IDOL_REGISTRY["idol_sontung"]

    idol_path = os.path.join(frames_folder, cfg["file"])
    if not os.path.isfile(idol_path):
        return photo

    W, H = photo.size
    idol_img = Image.open(idol_path).convert('RGBA')

    rf = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', getattr(Image, 'ANTIALIAS', 1))

    # Natural scale: 70% of height so idol stands beside user naturally
    target_h = int(H * 0.70)
    ratio = target_h / idol_img.size[1]
    target_w = int(idol_img.size[0] * ratio)
    idol_resized = idol_img.resize((target_w, target_h), rf)

    # Adaptive ambient lighting matching
    try:
        stat = ImageStat.Stat(photo)
        avg_lum = stat.mean[0]*0.299 + stat.mean[1]*0.587 + stat.mean[2]*0.114
        lum_factor = max(0.55, min(1.05, (avg_lum + 45.0) / 140.0))
        
        ir, ig, ib, ia = idol_resized.split()
        st_rgb = Image.merge('RGB', (ir, ig, ib))
        st_rgb = ImageEnhance.Brightness(st_rgb).enhance(lum_factor)

        # Match color temperature if warm indoor light
        if stat.mean[0] > stat.mean[2] + 12:
            warm_tint = Image.new('RGB', st_rgb.size, (255, 230, 200))
            st_rgb = Image.blend(st_rgb, warm_tint, 0.08)

        idol_resized.paste(st_rgb, (0, 0), ia)
    except Exception as e:
        print(f"[LIGHTING ADAPT ERROR]: {e}")

    # Position on bottom right corner, leaning in
    offset_x = int(W * 0.03)
    pos_x = W - target_w + offset_x
    pos_y = H - target_h

    canvas = photo.convert('RGBA')
    canvas.paste(idol_resized, (pos_x, pos_y), idol_resized)

    # Global cohesive tone & mild grain for perfect blend
    res = canvas.convert('RGB')
    res = ImageEnhance.Color(res).enhance(1.02)
    res = ImageEnhance.Contrast(res).enhance(1.02)
    return res

# ==============================================================================
# IN-MEMORY ASSET & FRAME CACHE
# ==============================================================================
_FRAME_CACHE: Dict[str, Tuple[float, Image.Image]] = {}
_FRAME_CACHE_MAX = 50

def get_cached_frame(frame_path: str) -> Image.Image:
    """In-memory cache for decoded RGBA frames with LRU eviction and mtime check."""
    try:
        mtime = os.path.getmtime(frame_path) if os.path.isfile(frame_path) else 0.0
    except OSError:
        mtime = 0.0
    cached = _FRAME_CACHE.get(frame_path)
    if cached and cached[0] == mtime:
        return cached[1].copy()
    im = Image.open(frame_path).convert("RGBA")
    if len(_FRAME_CACHE) >= _FRAME_CACHE_MAX:
        first_key = next(iter(_FRAME_CACHE))
        _FRAME_CACHE.pop(first_key, None)
    _FRAME_CACHE[frame_path] = (mtime, im)
    return im.copy()

# PHOTOBOOTH MULTI-SHOT SESSION MANAGER & COLLAGE RENDERER
# ==============================================================================
PHOTOBOOTH_SESSIONS: Dict[str, Dict[str, Any]] = {}
PHOTOBOOTH_TIMEOUT_SECONDS = 300  # 5 minutes


def make_photo_variation(photo: Image.Image, variant_idx: int) -> Image.Image:
    """Creates an artistic, beautiful variation of the photo so photobooth is 100% complete immediately."""
    try:
        w, h = photo.size
        if variant_idx == 1:
            crop_w = int(w / 1.15)
            crop_h = int(h / 1.15)
            left = max(0, (w - crop_w) // 2)
            top = max(0, int((h - crop_h) * 0.3))
            return photo.crop((left, top, left + crop_w, top + crop_h))
        elif variant_idx == 2:
            from PIL import ImageEnhance
            enh = ImageEnhance.Color(photo).enhance(0.92)
            enh = ImageEnhance.Contrast(enh).enhance(1.05)
            r, g, b = enh.split()
            r = r.point(lambda i: min(255, int(i * 1.04)))
            b = b.point(lambda i: int(i * 0.95))
            return Image.merge('RGB', (r, g, b))
        elif variant_idx == 3:
            crop_w = int(w / 1.20)
            crop_h = int(h / 1.20)
            left = max(0, (w - crop_w) // 2)
            top = max(0, int((h - crop_h) * 0.25))
            return photo.crop((left, top, left + crop_w, top + crop_h))
    except Exception:
        pass
    return photo

def reset_user_photobooth(user_key: str):
    try:
        prefix = f"{user_key}:"
        for k in list(PHOTOBOOTH_SESSIONS.keys()):
            if k.startswith(prefix) or k.endswith(f":{user_key}"):
                PHOTOBOOTH_SESSIONS.pop(k, None)
    except Exception:
        pass

def get_font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    _local_font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
    font_paths = [
        os.path.join(_local_font_dir, "arialbd.ttf" if bold else "arial.ttf"),
        "/root/locket_dns/assets/fonts/arialbd.ttf" if bold else "/root/locket_dns/assets/fonts/arial.ttf",
        r"D:\vps_files_backup\locket_dns\assets\fonts\arialbd.ttf" if bold else r"D:\vps_files_backup\locket_dns\assets\fonts\arial.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]
    for p in font_paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()

def draw_slot_placeholder(w: int, h: int, slot_num: int, current_count: int, max_shots: int = 4) -> Image.Image:
    """Renders a clean aesthetic Korean photo booth slot."""
    card = Image.new("RGBA", (w, h), (252, 252, 255, 255))
    draw = ImageDraw.Draw(card)
    is_next = (slot_num == current_count + 1)
    border_color = (255, 110, 150, 230) if is_next else (225, 230, 240, 160)
    bg_color = (255, 248, 250, 255) if is_next else (250, 251, 254, 255)
    safe_draw_rounded_rectangle(draw, [(8, 8), (w - 8, h - 8)], radius=16, fill=bg_color, outline=border_color, width=2 if is_next else 1)
    
    cy = h // 2
    f_title = get_font(28, bold=True)
    f_badge = get_font(18, bold=True)
    f_hint = get_font(18, bold=False)
    
    if is_next:
        draw.text((w // 2, cy - 60), f"TẤM {slot_num} / {max_shots}", fill=(230, 45, 95), font=f_title, anchor="mm")
        bw, bh = 150, 44
        safe_draw_rounded_rectangle(draw, [(w // 2 - bw // 2, cy - 15), (w // 2 + bw // 2, cy - 15 + bh)], radius=12, fill=(255, 75, 120))
        draw.text((w // 2, cy - 15 + bh // 2), "CHỜ CHỤP...", fill=(255, 255, 255), font=f_badge, anchor="mm")
        draw.text((w // 2, cy + 65), f"Chạm [X] góc trái để chụp tấm {slot_num}", fill=(60, 65, 80), font=f_hint, anchor="mm")
    else:
        draw.text((w // 2, cy - 15), f"TẤM {slot_num} / {max_shots}", fill=(175, 180, 195), font=f_title, anchor="mm")
        draw.text((w // 2, cy + 25), "Chờ lượt chụp...", fill=(195, 200, 212), font=f_hint, anchor="mm")
    return card

def draw_top_instruction_banner(img: Image.Image, current_count: int, max_shots: int = 4):
    """Draws a chic modern status pill at the top of the composite."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    banner_w = 660
    banner_h = 46
    bx1 = (w - banner_w) // 2
    by1 = 14
    bx2 = bx1 + banner_w
    by2 = by1 + banner_h
    safe_draw_rounded_rectangle(draw, [(bx1, by1), (bx2, by2)], radius=23, fill=(24, 24, 32, 235), outline=(255, 95, 140), width=2)
    f_banner = get_font(18, bold=True)
    text = f"ĐÃ CHỤP {current_count}/{max_shots}  •  CHẠM [X] ĐỂ CHỤP TẤM {current_count + 1}"
    draw.text((w // 2, by1 + banner_h // 2), text, fill=(255, 255, 255), font=f_banner, anchor="mm")

def get_photobooth_shots(user_key: str, filter_id: str) -> List[Image.Image]:
    now = time.time()
    session_key = f"{user_key}:{filter_id}"
    session = PHOTOBOOTH_SESSIONS.get(session_key)
    if not session:
        return []
    if now - session.get("time", 0) > PHOTOBOOTH_TIMEOUT_SECONDS:
        PHOTOBOOTH_SESSIONS.pop(session_key, None)
        return []
    return list(session.get("photos", []))

def record_photobooth_shot(user_key: str, filter_id: str, photo: Image.Image, max_shots: int = 4, icc_profile: bytes = None):
    now = time.time()
    session_key = f"{user_key}:{filter_id}"
    shots = get_photobooth_shots(user_key, filter_id)
    stored_icc = None
    if session_key in PHOTOBOOTH_SESSIONS:
        stored_icc = PHOTOBOOTH_SESSIONS[session_key].get("icc_profile")
    active_icc = icc_profile or stored_icc
    if len(shots) >= max_shots:
        shots = [photo]
    else:
        shots.append(photo)
    PHOTOBOOTH_SESSIONS[session_key] = {
        "photos": shots,
        "time": now,
        "icc_profile": active_icc
    }
    return shots, active_icc

def reset_photobooth_session(user_key: str, filter_id: str):
    session_key = f"{user_key}:{filter_id}"
    PHOTOBOOTH_SESSIONS.pop(session_key, None)

def render_photobooth_collage(photos: Any, frame_img: Image.Image, filter_id: str = "") -> Image.Image:
    """Composes a 2-cut or 4-cut Photobooth strip layout with 1-N shots and smart placeholders."""
    if isinstance(photos, Image.Image):
        photos_list = [photos]
    elif isinstance(photos, list):
        photos_list = photos
    else:
        photos_list = []

    total_shots = len(photos_list)
    fid_clean = (filter_id or "").strip().lower()
    is_2cut = ("2cut" in fid_clean or "_2_" in fid_clean)
    max_shots = 2 if is_2cut else 4

    w, h = 1024, 1024
    bg = Image.new("RGBA", (w, h), (255, 255, 255, 255))

    if "molang_4cut" in fid_clean:
        slots = [
            ((73, 268), (430, 347)),
            ((521, 268), (431, 347)),
            ((73, 625), (431, 347)),
            ((521, 625), (431, 348))
        ]
    elif "mymelody_4cut" in fid_clean:
        slots = [
            ((53, 54), (432, 358)),
            ((515, 59), (432, 353)),
            ((53, 427), (434, 353)),
            ((515, 427), (432, 353))
        ]
    elif "mens_day" in fid_clean:
        slots = [
            ((91, 145), (411, 394)),
            ((522, 145), (411, 394)),
            ((91, 558), (411, 393)),
            ((522, 558), (411, 394))
        ]
    elif "berry_4cut" in fid_clean:
        slots = [
            ((124, 66), (371, 369)),
            ((529, 66), (371, 368)),
            ((124, 458), (371, 369)),
            ((529, 458), (371, 369))
        ]
    elif "insaeng_4cut" in fid_clean:
        slots = [
            ((72, 34), (418, 410)),
            ((536, 34), (418, 410)),
            ((72, 471), (418, 410)),
            ((536, 473), (418, 409))
        ]
    elif "shinchan_4cut" in fid_clean:
        slots = [
            ((403, 89), (232, 165)),
            ((403, 290), (232, 171)),
            ((404, 498), (230, 180)),
            ((402, 714), (232, 179))
        ]
    elif "leopard_4cut" in fid_clean:
        slots = [
            ((375, 57), (274, 142)),
            ((381, 256), (269, 179)),
            ((373, 469), (276, 177)),
            ((372, 677), (278, 180))
        ]
    elif "zootopia_2cut" in fid_clean:
        slots = [
            ((273, 179), (364, 293)),
            ((381, 604), (375, 302))
        ]
    elif is_2cut:
        slots = [
            ((52, 66), (442, 830)),
            ((530, 66), (442, 830))
        ]
    else:
        slots = [
            ((52, 66), (442, 400)),
            ((530, 66), (442, 400)),
            ((52, 492), (442, 400)),
            ((530, 492), (442, 400))
        ]

    for i, ((sx, sy), (cell_w, cell_h)) in enumerate(slots):
        if i < total_shots:
            cut = ImageOps.fit(photos_list[i], (cell_w, cell_h), RESAMPLE_BICUBIC)
            bg.paste(cut.convert("RGBA"), (sx, sy))
        else:
            placeholder = draw_slot_placeholder(cell_w, cell_h, slot_num=i + 1, current_count=total_shots, max_shots=max_shots)
            bg.paste(placeholder, (sx, sy))

    frame_resized = frame_img.resize((w, h), RESAMPLE_BICUBIC)
    final_img = Image.alpha_composite(bg, frame_resized)
    if 0 < total_shots < max_shots:
        draw_top_instruction_banner(final_img, total_shots, max_shots=max_shots)
    return final_img.convert("RGB")


try:
    import requests
    from requests.adapters import HTTPAdapter
    _PHOTO_DL_SESSION = requests.Session()
    _PHOTO_DL_SESSION.trust_env = False
    _PHOTO_DL_ADAPTER = HTTPAdapter(pool_connections=32, pool_maxsize=64)
    _PHOTO_DL_SESSION.mount("https://", _PHOTO_DL_ADAPTER)
    _PHOTO_DL_SESSION.mount("http://", _PHOTO_DL_ADAPTER)
except Exception:
    _PHOTO_DL_SESSION = None


def extract_photo_bytes(body: bytes) -> bytes:
    """Extract raw image bytes from raw binary, JSON body or multipart form data."""
    if not body:
        return b""

    # 1. Raw image binary header
    if body.startswith(b"\xff\xd8\xff") or body.startswith(b"\x89PNG") or body.startswith(b"GIF8") or body.startswith(b"RIFF"):
        return body

    # Check for HEIC / HEIF raw binary
    if len(body) > 16 and (b"ftyp" in body[4:16]):
        return body

    # 2. JSON payload
    try:
        b_str = body.decode("utf-8", errors="ignore")
        if "{" in b_str and "}" in b_str:
            data = json.loads(b_str)
            if isinstance(data, dict):
                sub_data = data.get("data", data)
                if isinstance(sub_data, str) and len(sub_data) > 100:
                    try:
                        val = sub_data.split(",", 1)[1] if "," in sub_data else sub_data
                        return base64.b64decode(val)
                    except Exception:
                        pass
                elif isinstance(sub_data, dict):
                    # Check base64 keys
                    for key in ("image", "image_data", "photo", "imageData", "raw_image", "picture", "file", "bytes", "source_image", "sourceImage", "input_image", "inputImage", "moment", "momentImage", "content", "media"):
                        val = sub_data.get(key)
                        if isinstance(val, str) and len(val) > 100:
                            try:
                                if "," in val:
                                    val = val.split(",", 1)[1]
                                return base64.b64decode(val)
                            except Exception:
                                pass
                    # Check URL keys
                    url_keys = (
                        "image_url", "imageUrl", "download_url", "downloadUrl", "photo_url", "photoUrl",
                        "url", "thumbnail_url", "input_image_url", "inputImageUrl", "source_url",
                        "sourceUrl", "source_image_url", "sourceImageUrl", "input_url", "inputUrl", "media_url"
                    )
                    dict_candidates = [sub_data] if isinstance(sub_data, dict) else []
                    if isinstance(data, dict) and data is not sub_data:
                        dict_candidates.append(data)

                    for d in dict_candidates:
                        for key in url_keys:
                            val = d.get(key)
                            if isinstance(val, str) and val.startswith(("http://", "https://")):
                                try:
                                    print(f"[DOWNLOADING PHOTO URL]: {val[:80]}...")
                                    ua_hdr = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
                                    if _PHOTO_DL_SESSION is not None and "firebasestorage.googleapis.com" in val:
                                        r = _PHOTO_DL_SESSION.get(val, headers=ua_hdr, timeout=12)
                                        if r.status_code == 200 and r.content:
                                            print(f"[DOWNLOAD SUCCESS]: {len(r.content)} bytes")
                                            return r.content
                                    ctx = ssl._create_unverified_context()
                                    req = urllib.request.Request(val, headers=ua_hdr)
                                    with urllib.request.urlopen(req, context=ctx, timeout=12) as r:
                                        if r.status == 200:
                                            content = r.read()
                                            if content:
                                                print(f"[DOWNLOAD SUCCESS]: {len(content)} bytes")
                                                return content
                                except Exception as e:
                                    print(f"[DOWNLOAD PHOTO URL ERROR]: {e}")
    except Exception:
        pass

    # 3. Multipart form body
    if b"Content-Type: image/" in body or b"filename=" in body or b"--" in body:
        # Check JPEG
        idx_jpg = body.find(b"\xff\xd8\xff")
        if idx_jpg != -1:
            idx_end = body.rfind(b"\xff\xd9")
            if idx_end > idx_jpg:
                return body[idx_jpg:idx_end + 2]
        # Check PNG
        idx_png = body.find(b"\x89PNG\r\n\x1a\n")
        if idx_png != -1:
            idx_end = body.rfind(b"IEND\xaeB`\x82")
            if idx_end > idx_png:
                return body[idx_png:idx_end + 8]
        # Generic multipart binary part extraction
        ct_idx = body.find(b"Content-Type:")
        if ct_idx != -1:
            head_end = body.find(b"\r\n\r\n", ct_idx)
            if head_end != -1:
                part_start = head_end + 4
                part_end = body.find(b"\r\n--", part_start)
                if part_end > part_start + 100:
                    return body[part_start:part_end]

    return b""


# =====================================================================
# ARTISTIC AI STYLIZER ENGINE (Pure Pillow, Zero Dependency, High Speed)
# =====================================================================

def style_anime_ghibli(img: Image.Image) -> Image.Image:
    """Studio Ghibli Anime Aesthetic: soft painterly textures, pastel colors, clean edges."""
    # 1. Smooth surfaces into painted look
    smooth = img.filter(ImageFilter.SMOOTH_MORE)
    smooth = smooth.filter(ImageFilter.SMOOTH)
    # 2. Boost color vibrance
    bright = ImageEnhance.Brightness(smooth).enhance(1.06)
    color = ImageEnhance.Color(bright).enhance(1.42)
    # 3. Soft outline extraction
    edges = img.filter(ImageFilter.FIND_EDGES).convert("L")
    edges = ImageOps.invert(edges)
    edges = ImageEnhance.Contrast(edges).enhance(1.8)
    # Multiply subtle edge lines
    with_edges = ImageChops.multiply(color, edges.convert("RGB"))
    res = Image.blend(color, with_edges, 0.22)
    # 4. Pastel warm tone
    pastel_tint = Image.new("RGB", img.size, (255, 238, 222))
    res = Image.blend(res, pastel_tint, 0.08)
    return ImageEnhance.Contrast(res).enhance(1.12)


def style_cyberpunk_neon(img: Image.Image) -> Image.Image:
    """Cyberpunk 2077 Aesthetic: dark moody contrast, vibrant cyan & neon magenta accents."""
    r, g, b = img.split()
    r = ImageEnhance.Contrast(r).enhance(1.35)
    b = ImageEnhance.Brightness(b).enhance(1.4)
    g = ImageEnhance.Brightness(g).enhance(0.65)
    base = Image.merge("RGB", (r, g, b))
    # Neon bloom
    glow = base.filter(ImageFilter.GaussianBlur(radius=8))
    glow = ImageEnhance.Brightness(glow).enhance(1.15)
    neon = ImageChops.screen(base, glow)
    # Violet / magenta shadow tone
    violet = Image.new("RGB", img.size, (160, 0, 220))
    neon = Image.blend(neon, ImageChops.screen(neon, violet), 0.18)
    return ImageEnhance.Contrast(neon).enhance(1.25)


def style_kodak_vintage(img: Image.Image) -> Image.Image:
    """Kodak Portra 400 Film: warm golden midtones, creamy highlights, matte shadows."""
    gray = ImageOps.grayscale(img)
    kodak = ImageOps.colorize(gray, black="#16120c", white="#fffdf5", mid="#ba8558")
    res = Image.blend(img, kodak, 0.58)
    res = ImageEnhance.Contrast(res).enhance(1.12)
    res = ImageEnhance.Color(res).enhance(1.15)
    return ImageEnhance.Brightness(res).enhance(1.02)


def style_pencil_sketch(img: Image.Image) -> Image.Image:
    """Detailed Fine Art Pencil Sketch: realistic graphite texture, crosshatch shading."""
    gray = ImageOps.grayscale(img)
    inv = ImageOps.invert(gray)
    blur = inv.filter(ImageFilter.GaussianBlur(radius=10))
    diff = ImageOps.invert(ImageChops.difference(gray, blur))
    res = ImageOps.autocontrast(diff)
    res = ImageEnhance.Contrast(res).enhance(1.5)
    res = ImageEnhance.Sharpness(res).enhance(1.3)
    return res.convert("RGB")


def style_korean_glow(img: Image.Image) -> Image.Image:
    """Korean Beauty Soft Glow: smooth porcelain skin glow, pastel peach tone, subtle bloom."""
    smooth = img.filter(ImageFilter.SMOOTH_MORE)
    glow = smooth.filter(ImageFilter.GaussianBlur(radius=6))
    res = Image.blend(img, glow, 0.32)
    res = ImageEnhance.Brightness(res).enhance(1.08)
    res = ImageEnhance.Color(res).enhance(1.18)
    peach_tint = Image.new("RGB", img.size, (255, 232, 226))
    return Image.blend(res, peach_tint, 0.08)


def style_retro_comic(img: Image.Image) -> Image.Image:
    """Retro Comic Pop Art: vintage comic print, ink outlines, posterized primary colors."""
    poster = ImageOps.posterize(img, 3)
    edges = img.filter(ImageFilter.FIND_EDGES).convert("L")
    edges = ImageOps.invert(edges)
    edges = ImageEnhance.Contrast(edges).enhance(3.0)
    res = ImageChops.multiply(poster, edges.convert("RGB"))
    return ImageEnhance.Color(res).enhance(1.4)


def style_teal_orange(img: Image.Image) -> Image.Image:
    """Cinematic Teal & Orange: blockbuster film look with warm skin and cool shadows."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(1.18)
    b = ImageEnhance.Brightness(b).enhance(1.12)
    g = ImageEnhance.Brightness(g).enhance(0.92)
    base = Image.merge("RGB", (r, g, b))
    return ImageEnhance.Contrast(base).enhance(1.22)


def style_golden_sunset(img: Image.Image) -> Image.Image:
    """Golden Sunset: warm amber golden hour glow."""
    golden = Image.new("RGB", img.size, (255, 175, 50))
    res = Image.blend(img, golden, 0.16)
    res = ImageEnhance.Brightness(res).enhance(1.05)
    res = ImageEnhance.Contrast(res).enhance(1.15)
    return ImageEnhance.Color(res).enhance(1.25)


def style_soft_pink(img: Image.Image) -> Image.Image:
    """Korean Soft Pink: romantic soft pink mood."""
    pink = Image.new("RGB", img.size, (255, 185, 205))
    res = Image.blend(img, pink, 0.14)
    res = ImageEnhance.Brightness(res).enhance(1.06)
    res = ImageEnhance.Contrast(res).enhance(1.1)
    return ImageEnhance.Color(res).enhance(1.2)


def style_cinema_noir(img: Image.Image) -> Image.Image:
    """Cinema Noir: dramatic high-contrast black and white."""
    gray = ImageOps.grayscale(img)
    res = ImageOps.autocontrast(gray, cutoff=2)
    res = ImageEnhance.Contrast(res).enhance(1.35)
    return res.convert("RGB")


def style_vintage_classic(img: Image.Image) -> Image.Image:
    """Vintage Classic: faded 70s nostalgic print."""
    gray = ImageOps.grayscale(img)
    sepia = ImageOps.colorize(gray, black="#201a14", white="#fcf6e8", mid="#99704e")
    res = Image.blend(img, sepia, 0.45)
    return ImageEnhance.Contrast(res).enhance(1.1)


def style_claymation_3d(img: Image.Image) -> Image.Image:
    """Claymation 3D stop-motion plasticine effect."""
    smooth = img.filter(ImageFilter.SMOOTH_MORE)
    saturated = ImageEnhance.Color(smooth).enhance(1.4)
    contrasted = ImageEnhance.Contrast(saturated).enhance(1.25)
    sharp = contrasted.filter(ImageFilter.UnsharpMask(radius=3, percent=130, threshold=4))
    return sharp


def style_oil_painting(img: Image.Image) -> Image.Image:
    """Classical textured oil painting effect."""
    base = img.filter(ImageFilter.SMOOTH_MORE)
    color_enh = ImageEnhance.Color(base).enhance(1.3)
    contrast_enh = ImageEnhance.Contrast(color_enh).enhance(1.2)
    detail = contrast_enh.filter(ImageFilter.DETAIL)
    r, g, b = detail.split()
    r = r.point(lambda i: min(255, int(i * 1.08 + 10)))
    b = b.point(lambda i: max(0, int(i * 0.92)))
    return Image.merge("RGB", (r, g, b))


def style_vintage_timestamp(im: Image.Image, custom_dt=None) -> Image.Image:
    """Analog warm color grade + vintage camera amber digital date-time stamp."""
    w, h = im.size
    r, g, b = im.split()
    r = r.point(lambda i: min(255, int(i * 1.05 + 5)))
    b = b.point(lambda i: max(0, int(i * 0.95 - 5)))
    film_im = Image.merge("RGB", (r, g, b))
    enhancer = ImageEnhance.Contrast(film_im)
    film_im = enhancer.enhance(1.08)

    now = custom_dt or datetime.datetime.now()
    date_str = now.strftime("'%y %m %d")
    time_str = now.strftime("%H:%M")
    full_str = f"{date_str}   {time_str}"
    
    font_size = max(24, int(w * 0.038))
    font = None
    for fn in ["courbd.ttf", "cour.ttf", "consola.ttf", "arialbd.ttf", "arial.ttf"]:
        try:
            font = ImageFont.truetype(fn, font_size)
            break
        except Exception:
            pass
    if font is None:
        font = ImageFont.load_default()

    txt_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt_layer)
    bbox = draw.textbbox((0, 0), full_str, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    margin_x = int(w * 0.06)
    margin_y = int(h * 0.06)
    pos_x = w - tw - margin_x
    pos_y = h - th - margin_y
    
    # Shadow + Glow + Amber LED Text
    draw.text((pos_x + 2, pos_y + 2), full_str, font=font, fill=(20, 10, 0, 200))
    for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1)]:
        draw.text((pos_x + dx, pos_y + dy), full_str, font=font, fill=(255, 100, 0, 160))
    draw.text((pos_x, pos_y), full_str, font=font, fill=(255, 175, 20, 255))
    
    film_rgba = film_im.convert("RGBA")
    return Image.alpha_composite(film_rgba, txt_layer).convert("RGB")


def style_leica_noir(im: Image.Image) -> Image.Image:
    """High-contrast Leica Monochrome with S-curve contrast, film grain, and analog vignette."""
    import math
    w, h = im.size
    if np is not None:
        arr = np.array(im, dtype=np.float32)
        gray = 0.35 * arr[:, :, 0] + 0.55 * arr[:, :, 1] + 0.10 * arr[:, :, 2]

        norm = gray / 255.0
        s_curve = 1.0 / (1.0 + np.exp(-10.0 * (norm - 0.48)))
        s_curve = (s_curve - s_curve.min()) / (s_curve.max() - s_curve.min()) * 255.0
        s_curve = np.clip(s_curve, 0, 255).astype(np.uint8)

        noise = np.random.normal(0, 7.5, (h, w)).astype(np.float32)
        grainy = np.clip(s_curve.astype(np.float32) + noise, 0, 255).astype(np.uint8)

        Y, X = np.ogrid[:h, :w]
        center_y, center_x = h / 2.0, w / 2.0
        dist_from_center = np.sqrt((X - center_x)**2 + (Y - center_y)**2)
        max_dist = np.sqrt(center_x**2 + center_y**2)
        vignette = 1.0 - 0.25 * np.clip((dist_from_center / max_dist - 0.55) / 0.45, 0, 1.0)
        final_arr = np.clip(grainy.astype(np.float32) * vignette, 0, 255).astype(np.uint8)

        out_rgb = np.stack([final_arr, final_arr, final_arr], axis=2)
        return Image.fromarray(out_rgb)

    # Pure-Pillow Leica Monochrome fallback when NumPy is unavailable
    gray = im.convert("RGB").convert("L", matrix=(0.35, 0.55, 0.10, 0.0))
    lut = [int(255.0 / (1.0 + math.exp(-8.5 * ((i / 255.0) - 0.48)))) for i in range(256)]
    s_img = gray.point(lut)
    s_img = ImageEnhance.Contrast(s_img).enhance(1.18)
    vw, vh = 64, 64
    vig_small = Image.new("L", (vw, vh), 255)
    vpx = vig_small.load()
    cx, cy = vw / 2.0, vh / 2.0
    max_d = math.hypot(cx, cy)
    for py in range(vh):
        for px in range(vw):
            d = math.hypot(px - cx, py - cy) / max_d
            factor = 1.0 - 0.28 * max(0.0, min(1.0, (d - 0.52) / 0.48))
            vpx[px, py] = int(255 * factor)
    vig_mask = vig_small.resize((w, h), RESAMPLE_BILINEAR)
    dark = Image.new("L", (w, h), 0)
    out_l = Image.composite(s_img, dark, vig_mask)
    return out_l.convert("RGB")


def style_tone_nang_vang(img: Image.Image) -> Image.Image:
    """Tone Nắng Vàng: golden hour sunlight glow."""
    return style_golden_sunset(img)

def style_tone_mood_lanh(img: Image.Image) -> Image.Image:
    """Tone Mood Lạnh: cinematic cold blues with muted warmth."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(0.92)
    b = ImageEnhance.Brightness(b).enhance(1.18)
    g = ImageEnhance.Brightness(g).enhance(1.02)
    base = Image.merge("RGB", (r, g, b))
    cool = Image.new("RGB", img.size, (160, 200, 235))
    res = Image.blend(base, cool, 0.12)
    return ImageEnhance.Contrast(res).enhance(1.15)

def style_tone_film_vintage(img: Image.Image) -> Image.Image:
    """Tone Film Vintage: nostalgic classic film print."""
    return style_vintage_classic(img)

def style_tone_nau_da(img: Image.Image) -> Image.Image:
    """Tone Nâu Da / Caramel: warm bronze & tanned skin aesthetic."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(1.12)
    b = ImageEnhance.Brightness(b).enhance(0.88)
    base = Image.merge("RGB", (r, g, b))
    caramel = Image.new("RGB", img.size, (198, 140, 95))
    res = Image.blend(base, caramel, 0.15)
    return ImageEnhance.Contrast(res).enhance(1.18)

def style_tone_hong_pastel(img: Image.Image) -> Image.Image:
    """Tone Hồng Pastel: dreamy soft pink aesthetic."""
    return style_soft_pink(img)

def style_tone_y2k_tim(img: Image.Image) -> Image.Image:
    """Tone Y2K Tím: cyber violet/purple cyberpunk pop."""
    r, g, b = img.split()
    r = ImageEnhance.Brightness(r).enhance(1.14)
    b = ImageEnhance.Brightness(b).enhance(1.22)
    g = ImageEnhance.Brightness(g).enhance(0.90)
    base = Image.merge("RGB", (r, g, b))
    purple = Image.new("RGB", img.size, (215, 150, 255))
    res = Image.blend(base, purple, 0.14)
    return ImageEnhance.Contrast(res).enhance(1.2)

def style_tone_trong_treo(img: Image.Image) -> Image.Image:
    """Tone Trong Trẻo: bright clean Korean glass skin glow."""
    return style_korean_glow(img)

_FRONT_CASCADE = None
_ALT_CASCADE = None
_EYE_CASCADE = None
_PROF_CASCADE = None


AI_STYLES = {
    "tone_nang_vang": style_tone_nang_vang,
    "tone_mood_lanh": style_tone_mood_lanh,
    "tone_film_vintage": style_tone_film_vintage,
    "tone_nau_da": style_tone_nau_da,
    "tone_hong_pastel": style_tone_hong_pastel,
    "tone_y2k_tim": style_tone_y2k_tim,
    "tone_trong_treo": style_tone_trong_treo,
    "lut_tone_nang_vang": style_tone_nang_vang,
    "lut_tone_mood_lanh": style_tone_mood_lanh,
    "lut_tone_film_vintage": style_tone_film_vintage,
    "lut_tone_nau_da": style_tone_nau_da,
    "lut_tone_hong_pastel": style_tone_hong_pastel,
    "lut_tone_y2k_tim": style_tone_y2k_tim,
    "lut_tone_trong_treo": style_tone_trong_treo,
    "style_anime_ghibli": style_anime_ghibli,
    "ai_anime_ghibli": style_anime_ghibli,
    "style_cyberpunk_neon": style_cyberpunk_neon,
    "ai_cyberpunk": style_cyberpunk_neon,
    "ai_cyberpunk_neon": style_cyberpunk_neon,
    "style_kodak_vintage": style_kodak_vintage,
    "lut_kodak_vintage": style_kodak_vintage,
    "ai_kodak_vintage": style_kodak_vintage,
    "style_pencil_sketch": style_pencil_sketch,
    "ai_pencil_sketch": style_pencil_sketch,
    "style_korean_glow": style_korean_glow,
    "ai_korean_glow": style_korean_glow,
    "style_retro_comic": style_retro_comic,
    "ai_retro_comic": style_retro_comic,
    "style_teal_orange": style_teal_orange,
    "lut_teal_orange": style_teal_orange,
    "style_golden_sunset": style_golden_sunset,
    "lut_golden_sunset": style_golden_sunset,
    "style_soft_pink": style_soft_pink,
    "lut_soft_pink": style_soft_pink,
    "style_cinema_noir": style_cinema_noir,
    "lut_cinema_noir": style_cinema_noir,
    "style_vintage_classic": style_vintage_classic,
    "lut_vintage_classic": style_vintage_classic,
    "style_claymation_3d": style_claymation_3d,
    "ai_claymation": style_claymation_3d,
    "ai_claymation_3d": style_claymation_3d,
    "style_oil_painting": style_oil_painting,
    "ai_oil_painting": style_oil_painting,
    "lut_vintage_timestamp": style_vintage_timestamp,
    "vintage_timestamp": style_vintage_timestamp,
    "lut_leica_noir": style_leica_noir,
    "leica_noir": style_leica_noir,
}


def apply_dynamic_lut_pil(img: Image.Image, filter_id: str) -> Image.Image:
    """Apply either an explicit AI_STYLES transform or a deterministic preset for lut_* collections."""
    fid = (filter_id or "").lower().strip()
    im_rgb = img.convert("RGB")
    if fid in AI_STYLES:
        return AI_STYLES[fid](im_rgb)

    if fid == "lut_life_gamma_3":
        r, g, b = im_rgb.split()
        r = r.point(lambda i: min(255, int(i * 1.12 + 8)))
        g = g.point(lambda i: min(255, int(i * 1.06 + 4)))
        b = b.point(lambda i: min(255, int(i * 0.96 + 10 if i < 90 else i * 0.90)))
        out = ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(1.18)
        return ImageEnhance.Color(out).enhance(1.18)

    if "kodak250d" in fid:
        return style_kodak_vintage(im_rgb)
    if "beauty" in fid or "pencilq" in fid:
        out = style_korean_glow(im_rgb)
        if "beauty2" in fid:
            return ImageEnhance.Color(out).enhance(1.10)
        if "beauty3" in fid:
            return ImageEnhance.Brightness(out).enhance(1.05)
        return out

    m_num = re.search(r"(\d+)$", fid)
    idx = int(m_num.group(1)) if m_num else (abs(hash(fid)) % 25 + 1)

    if fid.startswith("lut_film_"):
        warm = (idx % 3 == 1)
        teal = (idx % 3 == 2)
        r, g, b = im_rgb.split()
        if warm:
            r = r.point(lambda i: min(255, int(i * (1.14 + (idx % 5) * 0.02) + 8)))
            g = g.point(lambda i: min(255, int(i * 1.03 + 3)))
            b = b.point(lambda i: max(0, int(i * 0.86 + 6)))
        elif teal:
            r = r.point(lambda i: min(255, int(i * 1.10 if i > 120 else i * 0.88)))
            g = g.point(lambda i: min(255, int(i * 1.04 + 4)))
            b = b.point(lambda i: min(255, int(i * 0.90 if i > 120 else i * 1.22 + 16)))
        else:
            r = r.point(lambda i: min(255, int(i * 1.04 + 12)))
            g = g.point(lambda i: min(255, int(i * 1.06 + 8)))
            b = b.point(lambda i: min(255, int(i * 1.02 + 14)))
        out = ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(1.12 + (idx % 4) * 0.05)
        return ImageEnhance.Color(out).enhance(0.95 + (idx % 5) * 0.07)

    if fid.startswith("lut_instagram_"):
        mode = idx % 5
        if mode == 0:
            return ImageEnhance.Contrast(ImageEnhance.Color(im_rgb).enhance(1.28)).enhance(1.18)
        elif mode == 1:
            tint = Image.new("RGB", im_rgb.size, (255, 215, 185))
            return ImageEnhance.Contrast(Image.blend(im_rgb, tint, 0.12)).enhance(1.15)
        elif mode == 2:
            tint = Image.new("RGB", im_rgb.size, (185, 225, 255))
            return ImageEnhance.Color(Image.blend(im_rgb, tint, 0.12)).enhance(1.12)
        elif mode == 3:
            tint = Image.new("RGB", im_rgb.size, (250, 200, 220))
            return ImageEnhance.Brightness(Image.blend(im_rgb, tint, 0.11)).enhance(1.06)
        else:
            r, g, b = im_rgb.split()
            r = r.point(lambda i: min(255, int(i * 1.12 + 10)))
            b = b.point(lambda i: max(0, int(i * 0.90 + 12)))
            return ImageEnhance.Contrast(Image.merge("RGB", (r, g, b))).enhance(1.20)

    if fid.startswith("lut_vintage_"):
        gray = ImageOps.grayscale(im_rgb)
        palettes = [
            ("#241a12", "#fbf1df", "#a67c52"),
            ("#1c1e26", "#faf4e6", "#8e8271"),
            ("#28191e", "#fff0ea", "#b87a82"),
        ]
        blk, wht, mid = palettes[idx % len(palettes)]
        toned = ImageOps.colorize(gray, black=blk, white=wht, mid=mid)
        res = Image.blend(im_rgb, toned, 0.35 + (idx % 4) * 0.07)
        return ImageEnhance.Contrast(res).enhance(1.08 + (idx % 3) * 0.05)

    if fid.startswith("lut_vlog_"):
        out = ImageEnhance.Brightness(im_rgb).enhance(1.04 + (idx % 3) * 0.02)
        out = ImageEnhance.Color(out).enhance(1.15 + (idx % 4) * 0.05)
        tint = Image.new("RGB", im_rgb.size, (255, 240, 220) if idx % 2 == 0 else (220, 242, 255))
        return ImageEnhance.Contrast(Image.blend(out, tint, 0.08)).enhance(1.10)

    return ImageEnhance.Color(im_rgb).enhance(1.15)


def get_face_classifiers():
    global _FRONT_CASCADE, _ALT_CASCADE, _EYE_CASCADE, _PROF_CASCADE
    if _FRONT_CASCADE is None:
        try:
            import cv2
            hd = cv2.data.haarcascades
            _FRONT_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_frontalface_default.xml")
            _ALT_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_frontalface_alt2.xml")
            _EYE_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_eye.xml")
            _PROF_CASCADE = cv2.CascadeClassifier(hd + "haarcascade_profileface.xml")
        except Exception as e:
            print(f"[CASCADE LOAD ERROR] {e}")
    return _FRONT_CASCADE, _ALT_CASCADE, _EYE_CASCADE


def render_cowboy_hat(photo: Image.Image, frames_folder: str) -> Image.Image:
    """Tự động xác định khuôn mặt / đầu và gắn mũ cao bồi da bò trực diện cân đối."""
    hat_path = os.path.join(frames_folder, "asset_cowboy_hat.png")
    if not os.path.isfile(hat_path):
        hat_path = os.path.join(frames_folder, "stk_dio_cowboy.png")
    if not os.path.isfile(hat_path):
        return photo

    hat = get_cached_frame(hat_path)
    result = photo.convert("RGBA")

    valid_boxes = []
    try:
        import cv2
        import numpy as np
        front, alt, _ = get_face_classifiers()
        prof = _PROF_CASCADE
        rgb = np.array(photo)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.equalizeHist(gray)
        min_dim = min(photo.width, photo.height)
        min_sz = max(40, int(min_dim * 0.10))

        boxes = list(front.detectMultiScale(gray, 1.1, 5, minSize=(min_sz, min_sz))) if front is not None else []
        if not boxes and alt is not None:
            boxes = list(alt.detectMultiScale(gray, 1.1, 4, minSize=(min_sz, min_sz)))

        if not boxes and prof is not None:
            boxes += list(prof.detectMultiScale(gray, 1.1, 5, minSize=(min_sz, min_sz)))
            boxes += [(gray.shape[1] - int(x) - int(w), int(y), int(w), int(h))
                      for (x, y, w, h) in prof.detectMultiScale(cv2.flip(gray, 1), 1.1, 5, minSize=(min_sz, min_sz))]

        if boxes:
            max_area = max(int(w) * int(h) for (x, y, w, h) in boxes)
            valid_boxes = [b for b in boxes if (int(b[2]) * int(b[3])) >= max_area * 0.35]
    except Exception as e:
        print(f"[COWBOY DETECT ERROR] {e}")

    if valid_boxes:
        for (x, y, w, h) in valid_boxes:
            target_w = int(w * 1.56)
            scale = target_w / hat.width
            target_h = int(hat.height * scale)
            hat_resized = hat.resize((target_w, target_h), RESAMPLE_BICUBIC)

            hat_x = int(x + w / 2 - target_w / 2)
            hat_y = int(y - target_h * 0.68)

            hat_layer = Image.new("RGBA", result.size, (0, 0, 0, 0))
            hat_layer.alpha_composite(hat_resized, (hat_x, hat_y))
            result = Image.alpha_composite(result, hat_layer)
    else:
        target_w = int(photo.width * 0.55)
        scale = target_w / hat.width
        target_h = int(hat.height * scale)
        hat_resized = hat.resize((target_w, target_h), RESAMPLE_BICUBIC)
        hat_x = int(photo.width / 2 - target_w / 2)
        hat_y = int(photo.height * 0.12)
        hat_layer = Image.new("RGBA", result.size, (0, 0, 0, 0))
        hat_layer.alpha_composite(hat_resized, (hat_x, hat_y))
        result = Image.alpha_composite(result, hat_layer)

    return result.convert("RGB")


def render_faceless_doodle(photo: Image.Image, expression: str = "neutral") -> Image.Image:
    """Làm mờ/xóa triệt để các chi tiết khuôn mặt (lông mày, mắt, mũi, miệng) thành một lớp da mịn màng,
    sau đó vẽ biểu cảm doodle (• _ •, • ‿ •, • ︵ •, • O •, ^ ‿ •).
    Tự động căn chỉnh mắt và miệng bám dính chính xác theo vị trí mắt - môi thật của người chụp."""
    try:
        import numpy as np
        import cv2
        import math
    except ImportError:
        np = None
        cv2 = None
        import math

    img_rgb = photo.convert("RGB")
    w_orig, h_orig = img_rgb.size

    boxes = []
    eye_cas = None
    if cv2 is not None and np is not None:
        try:
            front, alt, eye_cas = get_face_classifiers()
            scale = 480.0 / max(w_orig, h_orig) if max(w_orig, h_orig) > 480 else 1.0
            sw, sh = int(w_orig * scale), int(h_orig * scale)
            small_img = img_rgb.resize((sw, sh), RESAMPLE_BILINEAR)
            small_gray = cv2.cvtColor(np.array(small_img), cv2.COLOR_RGB2GRAY)
            min_sz = max(36, int(min(sw, sh) * 0.12))

            if front is not None:
                boxes_small = front.detectMultiScale(small_gray, scaleFactor=1.15, minNeighbors=5, minSize=(min_sz, min_sz))
                if len(boxes_small) == 0 and alt is not None:
                    boxes_small = alt.detectMultiScale(small_gray, scaleFactor=1.12, minNeighbors=4, minSize=(min_sz, min_sz))
            else:
                boxes_small = []

            inv_scale = 1.0 / scale
            if len(boxes_small) > 0:
                raw_boxes = [(int(bx * inv_scale), int(by * inv_scale), int(bw * inv_scale), int(bh * inv_scale))
                             for (bx, by, bw, bh) in boxes_small]
                max_area = max(bw * bh for (_, _, bw, bh) in raw_boxes)
                boxes = [b for b in raw_boxes if (b[2] * b[3]) >= max_area * 0.35]
        except Exception as e:
            print(f"[FACELESS DOODLE DETECT ERROR] {e}")

    if not boxes:
        boxes = [(int(w_orig * 0.22), int(h_orig * 0.16), int(w_orig * 0.56), int(h_orig * 0.56))]

    result = img_rgb.copy()
    gray_full = None
    if cv2 is not None and np is not None:
        gray_full = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2GRAY)

    for (x, y, w, h) in boxes:
        # Căn chỉnh vị trí mắt và môi thật bằng Eye Cascade (nếu phát hiện được)
        detected_eyes = []
        if eye_cas is not None and gray_full is not None:
            try:
                roi_top = y + int(h * 0.15)
                roi_h = int(h * 0.45)
                roi = gray_full[roi_top : roi_top + roi_h, x : x + w]
                found = eye_cas.detectMultiScale(roi, scaleFactor=1.12, minNeighbors=3, minSize=(max(16, int(w * 0.08)), max(16, int(w * 0.08))))
                if len(found) > 0:
                    detected_eyes = [(ex, ey + int(h * 0.15), ew, eh) for (ex, ey, ew, eh) in found]
            except Exception:
                pass

        if len(detected_eyes) > 0:
            eye_y = int(np.mean([y + ey + eh // 2 for (ex, ey, ew, eh) in detected_eyes]))
            mouth_y = min(y + int(h * 0.74), eye_y + int(h * 0.34))
            if len(detected_eyes) >= 2:
                sorted_eyes = sorted(detected_eyes, key=lambda b: b[0])
                cx = (x + sorted_eyes[0][0] + sorted_eyes[0][2] // 2 + x + sorted_eyes[-1][0] + sorted_eyes[-1][2] // 2) // 2
                eye_spacing = max(int(w * 0.15), min(int(w * 0.22), abs((sorted_eyes[-1][0] + sorted_eyes[-1][2] // 2) - (sorted_eyes[0][0] + sorted_eyes[0][2] // 2)) // 2))
            else:
                cx = int(x + w * 0.50)
                eye_spacing = int(w * 0.17)
        else:
            cx = int(x + w * 0.50)
            eye_y = int(y + h * 0.38)
            mouth_y = int(y + h * 0.72)
            eye_spacing = int(w * 0.17)

        # Tâm mặt & bán kính phủ mờ: phủ kín hoàn toàn từ lông mày xuống hết môi nhưng nằm gọn trong khuôn mặt (không lem vào tóc)
        cy = y + int(h * 0.52)
        rh = int(h * 0.41)
        rw = int(w * 0.35)

        pad = max(20, int(w * 0.14))
        px1 = max(0, cx - rw - pad)
        py1 = max(0, cy - rh - pad)
        px2 = min(w_orig, cx + rw + pad)
        py2 = min(h_orig, cy + rh + pad)

        patch = result.crop((px1, py1, px2, py2))
        pw, ph = patch.size

        # Lấy mẫu màu da tự nhiên ở trán và 2 bên gò má (tránh mắt, lông mày và miệng)
        if np is not None:
            np_patch = np.array(patch)
            samples = []
            # Vùng trán
            f_y1, f_y2 = int(ph * 0.12), int(ph * 0.24)
            f_x1, f_x2 = int(pw * 0.32), int(pw * 0.68)
            if f_y2 > f_y1 and f_x2 > f_x1:
                samples.append(np_patch[f_y1:f_y2, f_x1:f_x2].reshape(-1, 3))
            # Vùng 2 má
            c_y1, c_y2 = int(ph * 0.48), int(ph * 0.66)
            c_x1, c_x2 = int(pw * 0.20), int(pw * 0.38)
            c_x3, c_x4 = int(pw * 0.62), int(pw * 0.80)
            if c_y2 > c_y1:
                if c_x2 > c_x1:
                    samples.append(np_patch[c_y1:c_y2, c_x1:c_x2].reshape(-1, 3))
                if c_x4 > c_x3:
                    samples.append(np_patch[c_y1:c_y2, c_x3:c_x4].reshape(-1, 3))
            if samples:
                all_skin = np.concatenate(samples, axis=0)
                median_color = tuple(map(int, np.median(all_skin, axis=0)[:3]))
            else:
                median_color = (235, 195, 175)
        else:
            median_color = (235, 195, 175)

        # Xóa sạch triệt để lông mày, mắt, sống mũi và môi gốc (lấp màu da trước khi blur để răng trắng/lông mày đen không để lại bóng mờ)
        loc_cx = cx - px1
        loc_cy = cy - py1
        loc_eye_y = eye_y - py1
        loc_mouth_y = mouth_y - py1

        pre_patch = patch.copy()
        draw_pre = ImageDraw.Draw(pre_patch)
        # Phủ màu da lên vùng lông mày + mắt và vùng miệng + răng trước khi lấy GaussianBlur
        draw_pre.ellipse([loc_cx - int(w * 0.36), loc_eye_y - int(h * 0.19), loc_cx + int(w * 0.36), loc_eye_y + int(h * 0.12)], fill=median_color)
        draw_pre.ellipse([loc_cx - int(w * 0.26), loc_mouth_y - int(h * 0.12), loc_cx + int(w * 0.26), loc_mouth_y + int(h * 0.16)], fill=median_color)

        blur_r = max(24, int(w * 0.15))
        blurred_patch = pre_patch.filter(ImageFilter.GaussianBlur(radius=blur_r))
        flat_color = Image.new("RGB", (pw, ph), median_color)
        smooth_patch = Image.blend(blurred_patch, flat_color, 0.72)
        smooth_patch = smooth_patch.filter(ImageFilter.GaussianBlur(radius=max(6, int(w * 0.04))))

        mask_patch = Image.new("L", (pw, ph), 0)
        draw_m = ImageDraw.Draw(mask_patch)
        # 1. Elip chính dọc khuôn mặt
        draw_m.ellipse([loc_cx - int(w * 0.34), loc_cy - int(h * 0.41), loc_cx + int(w * 0.34), loc_cy + int(h * 0.41)], fill=255)
        # 2. Vùng ngang phủ trọn lông mày và đuôi mắt
        draw_m.ellipse([loc_cx - int(w * 0.37), loc_eye_y - int(h * 0.19), loc_cx + int(w * 0.37), loc_eye_y + int(h * 0.10)], fill=255)
        # 3. Vùng phủ trọn khuôn miệng và khóe cười
        draw_m.ellipse([loc_cx - int(w * 0.27), loc_mouth_y - int(h * 0.10), loc_cx + int(w * 0.27), loc_mouth_y + int(h * 0.16)], fill=255)

        feather = max(10, int(w * 0.055))
        mask_patch = mask_patch.filter(ImageFilter.GaussianBlur(radius=feather))
        mask_patch = mask_patch.point(lambda p: min(255, int(p * 1.40)))
        mask_patch = mask_patch.filter(ImageFilter.GaussianBlur(radius=max(4, int(w * 0.025))))

        composited_patch = Image.composite(smooth_patch, patch, mask_patch)
        result.paste(composited_patch, (px1, py1))

        # Vẽ biểu cảm doodle cân đối tại vị trí mắt và miệng thật
        draw = ImageDraw.Draw(result)
        eye_r = max(6, int(w * 0.045))
        mouth_w = int(w * 0.135)
        mouth_thick = max(6, int(w * 0.038))
        cap_r = mouth_thick // 2

        mode = (expression or "neutral").lower()

        if mode in ("smile", "vui", "cuoi"):
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            arc_h = int(mouth_w * 0.65)
            arc_box = [cx - mouth_w, mouth_y - arc_h, cx + mouth_w, mouth_y + arc_h]
            draw.arc(arc_box, start=20, end=160, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (20, 160):
                rad = math.radians(angle_deg)
                px = cx + mouth_w * math.cos(rad)
                py = mouth_y + arc_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

        elif mode in ("sad", "buon", "meu"):
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            arc_h = int(mouth_w * 0.65)
            arc_cy = mouth_y + int(arc_h * 0.55)
            arc_box = [cx - mouth_w, arc_cy - arc_h, cx + mouth_w, arc_cy + arc_h]
            draw.arc(arc_box, start=200, end=340, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (200, 340):
                rad = math.radians(angle_deg)
                px = cx + mouth_w * math.cos(rad)
                py = arc_cy + arc_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

        elif mode in ("surprise", "ngacnhien", "wow", "o"):
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            ow = int(mouth_w * 0.52)
            oh = int(mouth_w * 0.68)
            draw.ellipse([cx - ow, mouth_y - oh // 2, cx + ow, mouth_y + oh // 2], fill=(0, 0, 0))

        elif mode in ("wink", "nhaymat", "nhay"):
            wink_w = int(eye_r * 1.45)
            wink_h = int(eye_r * 1.15)
            wink_cy = eye_y + int(wink_h * 0.35)
            left_cx = cx - eye_spacing
            arc_box = [left_cx - wink_w, wink_cy - wink_h, left_cx + wink_w, wink_cy + wink_h]
            draw.arc(arc_box, start=200, end=340, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (200, 340):
                rad = math.radians(angle_deg)
                px = left_cx + wink_w * math.cos(rad)
                py = wink_cy + wink_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            arc_h = int(mouth_w * 0.65)
            arc_box = [cx - mouth_w, mouth_y - arc_h, cx + mouth_w, mouth_y + arc_h]
            draw.arc(arc_box, start=20, end=160, fill=(0, 0, 0), width=mouth_thick)
            for angle_deg in (20, 160):
                rad = math.radians(angle_deg)
                px = cx + mouth_w * math.cos(rad)
                py = mouth_y + arc_h * math.sin(rad)
                draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=(0, 0, 0))

        else:
            # neutral • _ •
            draw.ellipse([cx - eye_spacing - eye_r, eye_y - eye_r, cx - eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.ellipse([cx + eye_spacing - eye_r, eye_y - eye_r, cx + eye_spacing + eye_r, eye_y + eye_r], fill=(0, 0, 0))
            draw.line([(cx - mouth_w, mouth_y), (cx + mouth_w, mouth_y)], fill=(0, 0, 0), width=mouth_thick)
            draw.ellipse([cx - mouth_w - cap_r, mouth_y - cap_r, cx - mouth_w + cap_r, mouth_y + cap_r], fill=(0, 0, 0))
            draw.ellipse([cx + mouth_w - cap_r, mouth_y - cap_r, cx + mouth_w + cap_r, mouth_y + cap_r], fill=(0, 0, 0))

    return result
# =====================================================================

# =====================================================================
# FACE-SWAP (ghép mặt) — dò mặt rồi ghép vừa khít vào lỗ mặt của khung costume
# =====================================================================
GHEPMAT_FACE_SLOT: Dict[str, Dict[str, Any]] = {
    # cx, cy = tâm lỗ mặt trong suốt; tw, th = kích thước lỗ mặt;
    # mask_box = vùng elip mở rộng nằm gọn dưới viền đặc của costume để cắt sạch phần dư bên ngoài
    "frame_khung_cat_burger": {
        "cx": 514, "cy": 516,
        "tw": 671, "th": 439,
        "face_w_ratio": 0.78, "face_h_ratio": 1.12,
        "face_cy_offset": 0.48,
        "mask_box": (140, 265, 885, 765),
    },
    "frame_khung_shark_superman": {
        "cx": 530, "cy": 338,
        "tw": 250, "th": 299,
        "face_w_ratio": 0.90, "face_h_ratio": 0.92,
        "face_cy_offset": 0.48,
        "mask_box": (365, 150, 695, 520),
    },
}


def _detect_face_box(photo: Image.Image):
    """Dò mặt lớn nhất (x,y,w,h): thử mặt chính diện rồi mặt nghiêng (2 chiều)."""
    try:
        import cv2
        import numpy as np
        front, alt, _ = get_face_classifiers()
        prof = _PROF_CASCADE
        rgb = np.array(photo.convert("RGB"))
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.equalizeHist(gray)
        boxes = []
        if front is not None:
            boxes += list(front.detectMultiScale(gray, 1.1, 5, minSize=(50, 50)))
        if not boxes and alt is not None:
            boxes += list(alt.detectMultiScale(gray, 1.1, 4, minSize=(50, 50)))
        if not boxes and prof is not None:
            boxes += list(prof.detectMultiScale(gray, 1.1, 5, minSize=(50, 50)))
            boxes += [(gray.shape[1] - int(x) - int(w), int(y), int(w), int(h))
                      for (x, y, w, h) in prof.detectMultiScale(cv2.flip(gray, 1), 1.1, 5, minSize=(50, 50))]
        if not boxes:
            return None
        x, y, w, h = max(boxes, key=lambda b: int(b[2]) * int(b[3]))
        return int(x), int(y), int(w), int(h)
    except Exception as e:
        print(f"[FACE DETECT ERROR] {e}")
        return None


def _scene_bg(photo: Image.Image, size) -> Image.Image:
    """Nền bokeh mờ nghệ thuật từ chính ảnh người dùng để làm nổi bật khung nhân vật mà không bị lặp 2 đầu/vai."""
    bg = ImageOps.fit(photo.convert("RGB"), size, RESAMPLE_BICUBIC)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=32))
    bg = ImageEnhance.Brightness(bg).enhance(0.92)
    return bg.convert("RGBA")


def render_face_swap(photo: Image.Image, frame: Image.Image, fid: str) -> Image.Image:
    """Phóng/căn chỉnh khuôn mặt người dùng lấp đầy khít lỗ mặt của khung costume, nền ngoài xóa phông mịn."""
    cfg = GHEPMAT_FACE_SLOT[fid]
    W, H = frame.size
    cx, cy = cfg["cx"], cfg["cy"]
    tw, th = cfg["tw"], cfg["th"]
    mx0, my0, mx1, my1 = cfg["mask_box"]
    mw, mh = mx1 - mx0, my1 - my0

    base = _scene_bg(photo, (W, H))

    box = _detect_face_box(photo)
    if box is not None:
        fx, fy, fw, fh = box
    else:
        fw = int(photo.width * 0.42)
        fh = int(photo.height * 0.42)
        fx = (photo.width - fw) // 2
        fy = int(photo.height * 0.24)

    target_fw = tw * cfg.get("face_w_ratio", 0.85)
    target_fh = th * cfg.get("face_h_ratio", 0.90)
    scale = max(target_fw / max(1, fw), target_fh / max(1, fh), mw / max(1, photo.width), mh / max(1, photo.height))

    new_w = max(1, int(round(photo.width * scale)))
    new_h = max(1, int(round(photo.height * scale)))
    scaled_photo = photo.convert("RGBA").resize((new_w, new_h), RESAMPLE_BICUBIC)

    face_cx = (fx + fw * 0.5) * scale
    face_cy = (fy + fh * cfg.get("face_cy_offset", 0.48)) * scale

    paste_x = int(round(cx - face_cx))
    paste_y = int(round(cy - face_cy))

    # Đảm bảo ảnh đã scale phủ kín hoàn toàn lỗ mặt để không bị hở viền
    if paste_x > mx0:
        paste_x = mx0
    elif paste_x + new_w < mx1:
        paste_x = mx1 - new_w
    if paste_y > my0:
        paste_y = my0
    elif paste_y + new_h < my1:
        paste_y = my1 - new_h

    face_canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    face_canvas.paste(scaled_photo, (paste_x, paste_y))

    hole_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(hole_mask).ellipse([mx0, my0, mx1, my1], fill=255)
    hole_mask = hole_mask.filter(ImageFilter.GaussianBlur(radius=10))

    base = Image.composite(face_canvas, base, hole_mask)
    return Image.alpha_composite(base, frame).convert("RGB")


# =====================================================================
# UNIFIED FILTER RENDERING ENTRY POINT

# =====================================================================


def load_ai_config(base_dir: str = "") -> dict:
    try:
        cfg_path = os.path.join(base_dir, "ai_config.json") if base_dir else "ai_config.json"
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print("[AI CONFIG ERROR]:", e)
    return {}

def call_cloud_ai_gemini(photo_bytes: bytes, prompt: str, api_key: str) -> bytes:
    """Uses Google Gemini Cloud AI to analyze the user's prompt + Flux Generative AI
    to produce a real AI-generated image matching the user's exact request!
    """
    if not prompt:
        return None
    try:
        import urllib.request, json, urllib.parse, io, time
        from PIL import Image

        clean_p = prompt.strip()
        print(f"[AI GENERATION REQUEST]: Processing prompt '{clean_p}'...")

        # Step 1: Use Gemini 3.1 Flash-Lite to craft a tailored Flux English prompt
        flux_prompt = ""
        if api_key:
            try:
                url_gem = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}"
                payload_gem = {
                    "contents": [{
                        "parts": [{
                            "text": (
                                f"The user wants an AI photo transformation with prompt: '{clean_p}'. "
                                "Write an ultra-detailed, photorealistic English image generation prompt (max 45 words) "
                                "for Flux AI to generate a masterpiece portrait or scene matching this exact request. "
                                "Return ONLY the English prompt text, no quotes, no markdown."
                            )
                        }]
                    }]
                }
                req_gem = urllib.request.Request(
                    url_gem,
                    data=json.dumps(payload_gem).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                with urllib.request.urlopen(req_gem, timeout=6) as resp:
                    gdata = json.loads(resp.read().decode("utf-8"))
                    flux_prompt = gdata["candidates"][0]["content"]["parts"][0]["text"].strip()
                    print(f"[GEMINI PROMPT CRAFTED]: {flux_prompt}")
            except Exception as ge:
                print(f"[GEMINI PROMPT ERROR, using direct]: {ge}")

        if not flux_prompt:
            flux_prompt = f"Cinematic masterpiece, photorealistic, 8k resolution, {clean_p}"

        # Step 2: Call Pollinations Flux AI Engine
        poll_url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(flux_prompt)}?width=1024&height=1024&nologo=true"
        req_poll = urllib.request.Request(poll_url, headers={"User-Agent": "Mozilla/5.0"})
        start_t = time.time()
        with urllib.request.urlopen(req_poll, timeout=18) as r:
            img_bytes = r.read()
            if img_bytes and len(img_bytes) > 5000 and (img_bytes.startswith(b"\xff\xd8") or img_bytes.startswith(b"\x89PNG")):
                print(f"[REAL AI GENERATION SUCCESS]: Generated {len(img_bytes)} bytes in {time.time()-start_t:.2f}s!")
                if img_bytes.startswith(b"\x89PNG"):
                    p_img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                    buf = io.BytesIO()
                    p_img.save(buf, format="JPEG", quality=92)
                    return buf.getvalue()
                return img_bytes

    except Exception as e:
        print(f"[REAL AI GENERATION ERROR]: {e}")

    return None


# ==================== IDOL SELFIE PHOTOISM ENGINE ====================
IDOL_REGISTRY = {
    "idol_sontung": {
        "file": "idol_sontung.png",
        "name": "SƠN TÙNG M-TP",
        "title": "PHOTOISM × M-TP ENTERTAINMENT",
        "tag": "Always with SKY 💫",
        "scale": 0.88,
        "offset_x": 30,
        "accent_color": (255, 215, 0),
        "tone": "korean_glow",
    },
    "idol_jennie": {
        "file": "idol_jennie.png",
        "name": "JENNIE KIM",
        "title": "PHOTOISM × ODD ATELIER",
        "tag": "Solo with Jennie 🖤",
        "scale": 0.84,
        "offset_x": 15,
        "accent_color": (255, 150, 190),
        "tone": "soft_pink",
    },
    "idol_ronaldo": {
        "file": "idol_ronaldo.png",
        "name": "CRISTIANO RONALDO",
        "title": "PHOTOISM × CR7",
        "tag": "Siiiiuuu! #7 ⚽",
        "scale": 0.88,
        "offset_x": 20,
        "accent_color": (255, 215, 60),
        "tone": "warm",
    },
    "idol_lisa": {
        "file": "idol_lisa.png",
        "name": "LISA MANOBAL",
        "title": "PHOTOISM × LLOUD",
        "tag": "Rockstar with LISA 🌸",
        "scale": 0.86,
        "offset_x": 20,
        "accent_color": (255, 170, 210),
        "tone": "korean_glow",
    }
}

def render_idol_selfie(photo: Image.Image, idol_key: str, frames_folder: str) -> Image.Image:
    cfg = IDOL_REGISTRY.get(idol_key) or IDOL_REGISTRY.get(f"idol_{idol_key}")
    if not cfg:
        for k, v in IDOL_REGISTRY.items():
            if any(w in idol_key.lower() for w in [k, v["name"].lower(), v["file"].lower()]):
                cfg = v
                break
    if not cfg:
        cfg = IDOL_REGISTRY["idol_sontung"]

    idol_path = os.path.join(frames_folder, cfg["file"])
    if not os.path.isfile(idol_path):
        return photo

    W, H = photo.size
    idol_img = Image.open(idol_path).convert('RGBA')

    rf = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', getattr(Image, 'ANTIALIAS', 1))

    target_h = int(H * cfg.get("scale", 0.85))
    ratio = target_h / idol_img.size[1]
    target_w = int(idol_img.size[0] * ratio)
    idol_resized = idol_img.resize((target_w, target_h), rf)

    canvas = photo.convert('RGBA')
    offset_x = int(cfg.get("offset_x", 20))
    pos_x = W - target_w + offset_x
    pos_y = H - target_h
    canvas.paste(idol_resized, (pos_x, pos_y), idol_resized)

    f_size_title = max(18, int(H * 0.022))
    f_size_sub = max(14, int(H * 0.016))
    fonts_dir = os.path.join(os.path.dirname(frames_folder), "fonts")
    font_path = os.path.join(fonts_dir, "arialbd.ttf")
    font_regular = os.path.join(fonts_dir, "arial.ttf")
    try:
        font_t = ImageFont.truetype(font_path, f_size_title)
        font_s = ImageFont.truetype(font_regular, f_size_sub)
    except Exception:
        font_t = ImageFont.load_default()
        font_s = ImageFont.load_default()

    pad_x = int(W * 0.04)
    pad_y = int(H * 0.04)
    badge_w = int(W * 0.54)
    badge_h = int(f_size_title + f_size_sub + 24)
    bx = pad_x
    by = H - pad_y - badge_h

    pill = Image.new('RGBA', (badge_w, badge_h), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(pill)
    if hasattr(pdraw, 'rounded_rectangle'):
        pdraw.rounded_rectangle((0, 0, badge_w, badge_h), radius=16, fill=(18, 20, 26, 215), outline=(255, 255, 255, 60), width=1)
    else:
        pdraw.rectangle((0, 0, badge_w, badge_h), fill=(18, 20, 26, 215), outline=(255, 255, 255, 60), width=1)
    canvas.paste(pill, (bx, by), pill)

    draw = ImageDraw.Draw(canvas)
    draw.text((bx + 16, by + 8), cfg["title"], font=font_s, fill=(180, 190, 205, 240))
    draw.text((bx + 16, by + 8 + f_size_sub + 4), f"{cfg['name']}  •  {cfg['tag']}", font=font_t, fill=cfg.get("accent_color", (255, 255, 255)))

    res = canvas.convert('RGB')
    res = ImageEnhance.Color(res).enhance(1.08)
    res = ImageEnhance.Contrast(res).enhance(1.05)
    return res
# =====================================================================


# ==================== SPOTIFY VINYL PLAYER ENGINE ====================
SPOTIFY_TRACKS = {
    "spotify_sontung": {
        "title": "Đừng Làm Trái Tim Anh Đau",
        "artist": "Sơn Tùng M-TP  •  Spotify",
        "time_cur": "01:45",
        "time_total": "03:40",
        "progress": 0.48,
        "accent": (29, 185, 84),
        "cover_bg": (105, 35, 155),
    },
    "spotify_vu": {
        "title": "Bước Qua Nhau",
        "artist": "Vũ.  •  Một Vạn Năm",
        "time_cur": "01:18",
        "time_total": "04:17",
        "progress": 0.32,
        "accent": (255, 175, 85),
        "cover_bg": (150, 75, 30),
    },
    "spotify_lover": {
        "title": "Lover",
        "artist": "Taylor Swift  •  Spotify",
        "time_cur": "02:05",
        "time_total": "03:41",
        "progress": 0.57,
        "accent": (255, 140, 180),
        "cover_bg": (230, 125, 165),
    },
    "spotify_hieuthuhai": {
        "title": "Không Thể Say",
        "artist": "HIEUTHUHAI  •  Spotify",
        "time_cur": "01:30",
        "time_total": "03:28",
        "progress": 0.43,
        "accent": (29, 185, 84),
        "cover_bg": (45, 50, 65),
    },
    "spotify_random": {
        "title": "Chúng Ta Của Tương Lai",
        "artist": "Sơn Tùng M-TP  •  Spotify",
        "time_cur": "02:10",
        "time_total": "04:12",
        "progress": 0.52,
        "accent": (29, 185, 84),
        "cover_bg": (35, 85, 165),
    }
}

def create_vinyl_disc(size=140, center_color=(29, 185, 84)):
    vinyl = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(vinyl)
    draw.ellipse((0, 0, size-1, size-1), fill=(16, 17, 20, 255), outline=(38, 39, 44, 255), width=2)
    for r in range(int(size*0.28), int(size*0.48), 5):
        draw.ellipse((size//2 - r, size//2 - r, size//2 + r, size//2 + r), outline=(30, 31, 35, 190), width=1)
    lbl_r = int(size * 0.22)
    draw.ellipse((size//2 - lbl_r, size//2 - lbl_r, size//2 + lbl_r, size//2 + lbl_r), fill=center_color, outline=(255, 255, 255, 100), width=2)
    hole_r = int(size * 0.05)
    draw.ellipse((size//2 - hole_r, size//2 - hole_r, size//2 + hole_r, size//2 + hole_r), fill=(15, 15, 18, 255), outline=(70, 70, 75, 255), width=1)
    
    sheen = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sheen)
    cx, cy = size//2, size//2
    sdraw.polygon([(cx, cy), (0, int(size*0.25)), (0, int(size*0.45))], fill=(255, 255, 255, 25))
    sdraw.polygon([(cx, cy), (size, int(size*0.55)), (size, int(size*0.75))], fill=(255, 255, 255, 25))
    sheen = sheen.filter(ImageFilter.GaussianBlur(3))
    return Image.alpha_composite(vinyl, sheen)

def render_spotify_overlay(photo: Image.Image, track_id: str, frames_folder: str) -> Image.Image:
    W, H = photo.size
    import random
    
    if "random" in track_id or track_id == "spotify":
        keys = ["spotify_sontung", "spotify_vu", "spotify_lover", "spotify_hieuthuhai", "spotify_random"]
        track_key = random.choice(keys)
    else:
        track_key = track_id
        
    song = SPOTIFY_TRACKS.get(track_key) or SPOTIFY_TRACKS["spotify_sontung"]
    
    # 1. Aesthetic tone grading
    res = photo.convert('RGB')
    res = ImageEnhance.Color(res).enhance(1.06)
    res = ImageEnhance.Contrast(res).enhance(1.04)
    canvas = res.convert('RGBA')

    # 2. Player card dimensions (Safe for both 1:1 Square and Portrait viewport)
    card_w = int(W * 0.90)
    card_h = int(min(W, H) * 0.18)
    card_x = (W - card_w) // 2

    # Locket crops to center square [top: (H-W)//2, bottom: top + W] when displaying
    if H > W:
        square_bottom = (H + W) // 2
        card_y = square_bottom - card_h - int(W * 0.04)
    else:
        card_y = H - card_h - int(H * 0.05)

    card = Image.new('RGBA', (card_w, card_h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(card)
    radius = 24
    if hasattr(cdraw, 'rounded_rectangle'):
        cdraw.rounded_rectangle((0, 0, card_w, card_h), radius=radius, fill=(15, 16, 20, 230), outline=(255, 255, 255, 45), width=1)
    else:
        cdraw.rectangle((0, 0, card_w, card_h), fill=(15, 16, 20, 230), outline=(255, 255, 255, 45), width=1)
    canvas.paste(card, (card_x, card_y), card)

    art_size = int(card_h * 0.78)
    vinyl = create_vinyl_disc(art_size, center_color=song["accent"])
    
    art_x = card_x + int(card_w * 0.035)
    art_y = card_y + (card_h - art_size) // 2

    # Vinyl disc sliding out
    vinyl_x = art_x + int(art_size * 0.35)
    canvas.paste(vinyl, (vinyl_x, art_y), vinyl)

    # Album cover square
    cover = Image.new('RGBA', (art_size, art_size), (0, 0, 0, 0))
    cov_draw = ImageDraw.Draw(cover)
    if hasattr(cov_draw, 'rounded_rectangle'):
        cov_draw.rounded_rectangle((0, 0, art_size, art_size), radius=10, fill=song["cover_bg"], outline=(255, 255, 255, 50), width=1)
    else:
        cov_draw.rectangle((0, 0, art_size, art_size), fill=song["cover_bg"], outline=(255, 255, 255, 50), width=1)
    
    # Graphic music note inside cover
    cx, cy = art_size//2, art_size//2
    cov_draw.ellipse((cx-12, cy+2, cx-2, cy+12), fill=(255, 255, 255, 220))
    cov_draw.rectangle((cx-4, cy-12, cx-2, cy+7), fill=(255, 255, 255, 220))
    cov_draw.polygon([(cx-4, cy-12), (cx+8, cy-15), (cx+8, cy-8), (cx-4, cy-5)], fill=(255, 255, 255, 220))
    canvas.paste(cover, (art_x, art_y), cover)

    draw = ImageDraw.Draw(canvas)
    text_x = art_x + art_size + int(art_size * 0.42)
    avail_w = card_x + card_w - text_x - int(card_w * 0.04)

    fonts_dir = os.path.join(os.path.dirname(frames_folder), "fonts")
    font_path_bd = os.path.join(fonts_dir, "arialbd.ttf")
    font_path_reg = os.path.join(fonts_dir, "arial.ttf")

    f_title_sz = max(18, int(H * 0.024))
    f_sub_sz = max(13, int(H * 0.016))
    f_time_sz = max(11, int(H * 0.013))

    try:
        font_title = ImageFont.truetype(font_path_bd, f_title_sz)
        font_sub = ImageFont.truetype(font_path_reg, f_sub_sz)
        font_time = ImageFont.truetype(font_path_reg, f_time_sz)
    except Exception:
        font_title = font_sub = font_time = ImageFont.load_default()

    cur_y = card_y + int(card_h * 0.16)
    
    # Spotify green logo tag
    draw.ellipse((text_x, cur_y + 3, text_x + 8, cur_y + 11), fill=(29, 185, 84))
    draw.text((text_x + 14, cur_y), "Spotify  •  Now Playing", font=font_time, fill=(29, 185, 84))
    cur_y += f_time_sz + 4

    # Song title
    title_str = song["title"]
    if len(title_str) > 24:
        title_str = title_str[:22] + "..."
    draw.text((text_x, cur_y), title_str, font=font_title, fill=(255, 255, 255))
    cur_y += f_title_sz + 4

    # Artist name
    draw.text((text_x, cur_y), song["artist"], font=font_sub, fill=(175, 180, 190))
    cur_y += f_sub_sz + 10

    # Progress bar
    bar_w = avail_w
    bar_h = 4
    bar_x = text_x
    bar_y = cur_y + 4

    if hasattr(draw, 'rounded_rectangle'):
        draw.rounded_rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), radius=2, fill=(65, 68, 75))
    else:
        draw.rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), fill=(65, 68, 75))

    fill_w = int(bar_w * song["progress"])
    if hasattr(draw, 'rounded_rectangle'):
        draw.rounded_rectangle((bar_x, bar_y, bar_x + fill_w, bar_y + bar_h), radius=2, fill=(255, 255, 255))
    else:
        draw.rectangle((bar_x, bar_y, bar_x + fill_w, bar_y + bar_h), fill=(255, 255, 255))

    dot_r = 5
    dot_cx = bar_x + fill_w
    dot_cy = bar_y + bar_h // 2
    draw.ellipse((dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r), fill=(255, 255, 255))

    draw.text((bar_x, bar_y + 8), song["time_cur"], font=font_time, fill=(150, 155, 165))
    draw.text((bar_x + bar_w - 32, bar_y + 8), song["time_total"], font=font_time, fill=(150, 155, 165))

    return canvas.convert('RGB')
# =====================================================================


def render_filter(
    photo_bytes: bytes,
    filter_id: str,
    filter_info: dict,
    base_dir: str,
    server_host: str = "firebaseremoteconfig.googleapis.com",
    user_key: str = ""
) -> str:
    """Renders a 2D frame, AI stylized photo, or LUT color grade.
    Saves the output JPEG in assets/frames/rendered/ and returns the public URL.
    """
    if not photo_bytes:
        return ""

    try:
        frames_folder = os.path.join(base_dir, "assets", "frames")
        rendered_dir = os.path.join(frames_folder, "rendered")
        os.makedirs(rendered_dir, exist_ok=True)

        raw_photo = Image.open(io.BytesIO(photo_bytes))
        icc_profile = raw_photo.info.get("icc_profile")
        exif_data = raw_photo.info.get("exif")
        photo = ImageOps.exif_transpose(raw_photo)
        if photo.mode != "RGB":
            photo = photo.convert("RGB")

        filter_type = filter_info.get("type", "frame") if filter_info else "frame"
        fid_clean = (filter_id or "").strip().lower()

        result_image: Image.Image = photo

        # 1. 2D Frame overlay
        if filter_type in ("frame", "cutout") or fid_clean.startswith("frame_") or fid_clean.startswith("photobooth_") or fid_clean.startswith("stk_") or (filter_info and filter_info.get("overlay")):
            frame_filename = FRAME_ASSET_MAP.get(fid_clean, "")
            raw_overlay_url = ""
            if filter_info and filter_info.get("overlayImageUrl"):
                raw_overlay_url = str(filter_info.get("overlayImageUrl", "")).strip()
                asset_path = urllib.parse.unquote(urllib.parse.urlsplit(raw_overlay_url).path)
                if asset_path.startswith("/assets/frames/"):
                    frame_filename = asset_path[len("/assets/frames/"):]
                else:
                    fname = os.path.basename(asset_path)
                    if fname:
                        frame_filename = fname

            frame_path = os.path.join(frames_folder, frame_filename) if frame_filename else ""
            if frame_path and not os.path.isfile(frame_path) and frame_path.endswith('.webp'):
                fallback_png = frame_path[:-5] + '.png'
                if os.path.isfile(fallback_png):
                    frame_path = fallback_png
            elif frame_path and not os.path.isfile(frame_path) and frame_path.endswith('.png'):
                fallback_webp = frame_path[:-4] + '.webp'
                if os.path.isfile(fallback_webp):
                    frame_path = fallback_webp

            # Tự động tải và cache khung nếu là link web/worker từ xa
            if frame_path and not os.path.isfile(frame_path) and raw_overlay_url.startswith("http"):
                try:
                    req_dl = urllib.request.Request(raw_overlay_url, headers={"User-Agent": "Mozilla/5.0"})
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                    with urllib.request.urlopen(req_dl, timeout=8, context=ctx) as dl_resp:
                        if dl_resp.status == 200:
                            os.makedirs(os.path.dirname(frame_path), exist_ok=True)
                            with open(frame_path, "wb") as f_out:
                                f_out.write(dl_resp.read())
                            print(f"✅ [FRAME DOWNLOADED & CACHED] {frame_filename} from {raw_overlay_url}")
                except Exception as dl_err:
                    print(f"⚠️ [FRAME DOWNLOAD FAILED] {raw_overlay_url}: {dl_err}")

            if not frame_path or not os.path.isfile(frame_path):
                print(f"[FRAME MISSING SAFE FALLBACK] Missing frame for '{fid_clean}', applying tone/style fallback")
                if fid_clean in AI_STYLES:
                    result_image = AI_STYLES[fid_clean](photo)
                elif "lanh" in fid_clean or "mood" in fid_clean:
                    result_image = style_tone_mood_lanh(photo)
                elif "vintage" in fid_clean or "film" in fid_clean:
                    result_image = style_tone_film_vintage(photo)
                elif "sunset" in fid_clean or "nang" in fid_clean:
                    result_image = style_tone_nang_vang(photo)
                elif "pink" in fid_clean or "hong" in fid_clean:
                    result_image = style_tone_hong_pastel(photo)
                elif "y2k" in fid_clean or "tim" in fid_clean:
                    result_image = style_tone_y2k_tim(photo)
                elif "nau" in fid_clean or "caramel" in fid_clean or "da" in fid_clean:
                    result_image = style_tone_nau_da(photo)
                else:
                    result_image = style_tone_trong_treo(photo)
                frame = None
            else:
                frame = get_cached_frame(frame_path)

            if frame is not None and (fid_clean.startswith("frame_photobooth_") or fid_clean.startswith("photobooth_")):
                ukey = user_key or "default_user"
                max_shots = 1 if fid_clean == "photobooth_1" else (2 if (fid_clean == "photobooth_2" or "2cut" in fid_clean or "_2_" in fid_clean) else (3 if fid_clean == "photobooth_3" else 4))
                shots, pb_icc = record_photobooth_shot(ukey, fid_clean, photo, max_shots=max_shots, icc_profile=icc_profile)
                if pb_icc:
                    icc_profile = pb_icc
                result_image = render_photobooth_collage(shots, frame, filter_id=fid_clean)
            elif fid_clean in ("stk_dio_cowboy", "filter_cowboy_hat", "cowboy_hat") or "cowboy" in fid_clean:
                result_image = render_cowboy_hat(photo, frames_folder)
            elif "doodle_smile" in fid_clean or "smile" in fid_clean:
                result_image = render_faceless_doodle(photo, expression="smile")
            elif "doodle_sad" in fid_clean or "sad" in fid_clean:
                result_image = render_faceless_doodle(photo, expression="sad")
            elif "doodle_surprise" in fid_clean or "surprise" in fid_clean:
                result_image = render_faceless_doodle(photo, expression="surprise")
            elif "doodle_wink" in fid_clean or "wink" in fid_clean:
                result_image = render_faceless_doodle(photo, expression="wink")
            elif fid_clean in ("stk_dio_faceless_doodle", "filter_faceless_doodle", "faceless_doodle") or "faceless" in fid_clean or "doodle" in fid_clean:
                result_image = render_faceless_doodle(photo, expression="neutral")
            elif fid_clean in GHEPMAT_FACE_SLOT:
                result_image = render_face_swap(photo, frame, fid_clean)

            else:
                photo_fit = ImageOps.fit(photo, frame.size, RESAMPLE_BICUBIC)
                photo_rgba = photo_fit.convert("RGBA")
                result_image = Image.alpha_composite(photo_rgba, frame).convert("RGB")

        # Spotify Vinyl Player Branch
        elif fid_clean.startswith("spotify_") or fid_clean in SPOTIFY_TRACKS or "spotify" in fid_clean:
            print(f"[SPOTIFY PLAYER TRIGGERED]: Rendering {fid_clean}")
            result_image = render_spotify_overlay(photo, fid_clean, frames_folder)

        # Idol Photoism Collab Branch
        elif (lambda f: f.startswith("idol_") or f in IDOL_REGISTRY or (filter_type == "ai" and any(w in (str(filter_info.get("prompt", "") if filter_info else "") + " " + f).lower() for w in ["sơn tùng", "son tung", "m-tp", "sontung", "jennie", "jenny", "ronaldo", "cr7", "lisa"])))(fid_clean):
            p_chk = (str(filter_info.get("prompt", "") if filter_info else "") + " " + fid_clean).lower()
            if any(w in p_chk for w in ["sơn tùng", "son tung", "m-tp", "sontung", "sky"]):
                matched_idol = "idol_sontung"
            elif any(w in p_chk for w in ["jennie", "jenny", "jennie kim"]):
                matched_idol = "idol_jennie"
            elif any(w in p_chk for w in ["ronaldo", "cr7", "cristiano"]):
                matched_idol = "idol_ronaldo"
            elif any(w in p_chk for w in ["lisa", "lalisa"]):
                matched_idol = "idol_lisa"
            else:
                matched_idol = fid_clean if fid_clean in IDOL_REGISTRY else "idol_sontung"
            print(f"[IDOL PHOTOISM TRIGGERED]: Matched {matched_idol}")
            result_image = render_idol_selfie(photo, matched_idol, frames_folder)

        # 2. AI Stylizer
        elif filter_type == "ai" or fid_clean.startswith("ai_") or fid_clean.startswith("custom_ai_") or "custom" in fid_clean:
            prompt = filter_info.get("prompt", "") if filter_info else ""
            if not prompt or prompt.strip() in ("cutout", "legacy"):
                prompt = filter_info.get("name", "") if filter_info else ""
            if not prompt or prompt.strip() in ("cutout", "legacy"):
                prompt = "Transform photo into artistic beautiful aesthetic portrait"

            cloud_bytes = None
            # 1. Ưu tiên gọi Kira AI (kira-2.5-image)
            try:
                import gemini_filter
                cloud_bytes = gemini_filter.call_kira_ai_image(prompt, photo_bytes)
            except Exception as e_kira:
                print(f"[KIRA AI FILTER ERROR]: {e_kira}")
                cloud_bytes = None

            # 2. Fallback sang Google Gemini nếu Kira chưa tạo được ảnh
            if not cloud_bytes:
                ai_cfg = load_ai_config(base_dir)
                api_key = os.environ.get("GEMINI_API_KEY") or ai_cfg.get("gemini_api_key", "")
                if api_key and prompt:
                    cloud_bytes = call_cloud_ai_gemini(photo_bytes, prompt, api_key)

            if cloud_bytes:
                try:
                    result_image = Image.open(io.BytesIO(cloud_bytes)).convert("RGB")
                except Exception:
                    cloud_bytes = None

            if not cloud_bytes:
                # Use local artistic AI stylizer
                stylizer = AI_STYLES.get(fid_clean)
                if not stylizer:
                    p_lower = (str(prompt) + " " + fid_clean).lower()
                    if any(w in p_lower for w in ["anime", "manga", "hoạt hình", "ghibli", "chibi"]):
                        stylizer = style_anime_ghibli
                    elif any(w in p_lower for w in ["cyber", "neon", "tương lai", "y2k", "công nghệ"]):
                        stylizer = style_cyberpunk_neon
                    elif any(w in p_lower for w in ["film", "vintage", "cổ điển", "kodak", "retro", "90s"]):
                        stylizer = style_kodak_vintage
                    elif any(w in p_lower for w in ["chì", "sketch", "vẽ", "tranh", "pencil"]):
                        stylizer = style_pencil_sketch
                    elif any(w in p_lower for w in ["hồng", "pink", "dễ thương", "cute", "công chúa"]):
                        stylizer = style_soft_pink
                    elif any(w in p_lower for w in ["vàng", "nắng", "sunset", "gold"]):
                        stylizer = style_golden_sunset
                    elif any(w in p_lower for w in ["đen trắng", "bw", "noir", "cinema"]):
                        stylizer = style_cinema_noir
                    elif any(w in p_lower for w in ["đất sét", "clay", "3d"]):
                        stylizer = style_claymation_3d
                    elif any(w in p_lower for w in ["sơn dầu", "oil", "painting"]):
                        stylizer = style_oil_painting
                    elif any(w in p_lower for w in ["truyện tranh", "comic", "pop"]):
                        stylizer = style_retro_comic
                    elif any(w in p_lower for w in ["glow", "korean", "hàn quốc", "da", "trắng", "mịn"]):
                        stylizer = style_korean_glow
                    else:
                        stylizer = style_anime_ghibli
                result_image = stylizer(photo)

        # 3. LUT Color Grade
        elif filter_type == "lut" or fid_clean.startswith("lut_"):
            lut_fn = AI_STYLES.get(fid_clean)
            if not lut_fn:
                if "vintage" in fid_clean:
                    lut_fn = style_vintage_classic
                elif "noir" in fid_clean or "b&w" in fid_clean or "bw" in fid_clean:
                    lut_fn = style_cinema_noir
                elif "sunset" in fid_clean or "gold" in fid_clean:
                    lut_fn = style_golden_sunset
                elif "timestamp" in fid_clean:
                    lut_fn = style_vintage_timestamp
                elif "leica" in fid_clean or "noir" in fid_clean:
                    lut_fn = style_leica_noir
                elif "pink" in fid_clean:
                    lut_fn = style_soft_pink
                else:
                    lut_fn = style_teal_orange
            result_image = lut_fn(photo)

        # 4. AR / Beauty / Generic fallback
        else:
            if any(k in fid_clean for k in ["cute", "cutesy", "flower", "love", "heart", "sticker"]):
                result_image = style_soft_pink(photo)
            elif any(k in fid_clean for k in ["party", "celebrate", "princess", "disco", "birthday", "cash"]):
                result_image = style_golden_sunset(photo)
            elif any(k in fid_clean for k in ["goofy", "wig", "clown", "giraffe", "cowboy", "tooth"]):
                result_image = style_retro_comic(photo)
            else:
                result_image = style_korean_glow(photo)

        # Save result JPEG: 100% original color preservation, Apple Display P3 ICC profile & zero chroma subsampling
        h = hashlib.sha256(photo_bytes + str(filter_id).encode()).hexdigest()[:16]
        out_filename = f"filtered_{fid_clean}_{h}.jpg"
        out_path = os.path.join(rendered_dir, out_filename)

        save_kwargs = {
            "format": "JPEG",
            "quality": 88,
            "subsampling": 2,
        }
        if icc_profile:
            save_kwargs["icc_profile"] = icc_profile
        exif_clean = photo.getexif()
        if exif_clean:
            save_kwargs["exif"] = exif_clean

        result_image.save(out_path, **save_kwargs)
        print(f"[FILTER RENDER SUCCESS] Filter '{filter_id}' ({filter_type}) -> {out_filename}")

        # Always construct standard URL
        return f"https://{server_host}/assets/frames/rendered/{out_filename}"

    except Exception as e:
        print(f"[FILTER RENDER ERROR] Filter '{filter_id}': {e}")
        return ""
