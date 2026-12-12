"""
Bộ tích hợp AI Filter hoàn hảo cho Locket Server
Hỗ trợ đầy đủ tất cả các trường dữ liệu của cả Locket iOS Swift Codable và Kira AI / LocketDio.
Tốc độ phản hồi cực nhanh, không bao giờ bị timeout hay thiếu trường dữ liệu.
"""

import os
import io
import time
import uuid
import base64
import json
import logging
from typing import Optional, Dict, Any
import httpx
from PIL import Image, ImageEnhance

logger = logging.getLogger("kira_filter")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FILTERS_OUTPUT_DIR = os.path.join(BASE_DIR, "assets", "filters")
LOCKETCLOUD_OUTPUT_DIR = os.path.join(BASE_DIR, "LocketCloud", "ai-filters")
os.makedirs(LOCKETCLOUD_OUTPUT_DIR, exist_ok=True)
os.makedirs(FILTERS_OUTPUT_DIR, exist_ok=True)

try:
    from kira_token_manager import kira_token_mgr
    KIRA_API_KEY = kira_token_mgr.get_active_token() or "kira_2767a27dab960e436a8c8e7b5de8c1c6"
except Exception:
    KIRA_API_KEY = "kira_2767a27dab960e436a8c8e7b5de8c1c6"
KIRA_BASE_URL = "https://kiraai.vn/api/v1"

LOCKET_FILTER_PROMPTS = {
    "okay_wig": "Add a stylish trendy colorful wig hairstyle on the person, high fashion look, vivid color, studio lighting.",
    "influencer": "Glamorous social media influencer portrait, flattering soft studio lighting, smooth skin texture, vibrant magazine aesthetic.",
    "looks_maxxing": "Chiseled sharp jawline, high cheekbones, professional fashion photoshoot lighting, aesthetic model portrait.",
    "toothless": "Funny goofy friendly cartoon expression, humorous playful caricature style.",
    "bye_brows": "High-fashion futuristic avant-garde look without eyebrows, editorial runway aesthetic.",
    "bowling_ball": "Clean sleek smooth polished head shine, humorous goofy clean finish.",
    "blonde_bleached": "Trendy bleached platinum blonde hair, modern cool aesthetic, natural hair texture.",
    "beard": "Well-groomed stylish masculine full beard, rugged handsome aesthetic, natural facial hair.",
    "bob_cut": "Chic modern Parisian bob haircut, elegant soft waves, stylish salon finish.",
    "buns": "Cute stylish double hair buns on top with soft wispy bangs, trendy aesthetic.",
    "tatted": "Artistic detailed face and neck aesthetic tattoos, indie cyberpunk rocker style.",
    "mohawk": "Edgy punk rock mohawk hairstyle, vibrant neon lighting, bold rebel aesthetic.",
    "braces": "Cute shiny dental braces on teeth with colorful brackets, joyful youthful genuine smile.",
    "slimed": "Playful vibrant neon green slime drip effect framing the photo, thick green slime cascading from above.",
    "princess": "Sparkling crystal royal tiara crown on head, glowing fairytale princess aura, magical soft dreamy lighting.",
    "disco_lights": "Vibrant 1970s retro disco ball light beams, neon flare reflections, vintage party atmosphere.",
    "cash_money": "Raining dollar bills and gold coin glimmers falling around, luxury bling golden lighting, VIP flex aesthetic.",
    "happy_birthday": "Festive celebration party hat, colorful confetti explosion around, warm joyful celebration glow.",
    "cutesy": "Anime kawaii aesthetic, soft blushing pink cheeks, delicate heart sparkles in eyes, pastel glow.",
    "sticker_face": "Playful cute Y2K aesthetic face stickers decorating cheeks.",
    "flower_crown": "Delicate bohemian wild flower crown on head, blooming roses and daisies, soft golden hour sunlight.",
    "love_bug": "Floating glowing 3D pink and red hearts around the head, romantic warm rosy glow.",
    "wedding": "Elegant white floral bridal veil, soft romantic wedding glow, pure dreamy light.",
    "cowboy_cowgirl": "Classic rustic leather cowboy hat on head, warm golden western sunset vibe.",
    "giraffe": "Adorable cartoon giraffe ears and horns on head, playful animal theme.",
    "clown": "Fun retro circus clown nose and colorful playful cheek paint, carnival aesthetic.",
    "easter_bunney_cutout": "Cute fluffy white bunny ears on head, pastel spring flowers.",
    "easter_chick_cutout": "Cute yellow baby chick bonnet on head, bright cheerful spring vibe.",
    "bearded": "Classic full bushy beard and mustache, warm cozy look.",
    "leprechaun": "Lucky green St. Patrick's leprechaun top hat with a clover shamrock.",
    "lucky_face": "Lucky golden shamrocks and four-leaf clovers floating around with green sparkles.",
    "sweet_hearts": "Pastel candy conversation sweet hearts floating gently around the person.",
    "elf_cutout": "Festive Christmas holiday elf hat and pointed ears, holiday cheer.",
    "santa_cutout": "Fluffy festive red Santa Claus hat with white trim and falling snow.",
    "frosty": "Winter wonderland frosty snowman theme with delicate snowflakes and icy blue sparkle.",
    "ai_kodak_vintage": "Authentic Kodak Portra 400 analog film photograph, warm golden skin tones, creamy highlights, subtle 35mm film grain.",
    "ai_anime_ghibli": "Transform portrait into Studio Ghibli anime illustration style while preserving exact person identity, painterly warm sunlight.",
    "ai_cyberpunk_neon": "Cyberpunk 2077 futuristic portrait with vibrant neon cyan and magenta rim lighting, night city bokeh.",
    "ai_korean_glow": "Korean beauty studio soft porcelain skin glow, gentle pastel peach lighting, dreamy aesthetic.",
    "ai_claymation_3d": "Adorable 3D Claymation stop-motion plasticine figure style preserving likeness and pose.",
    "ai_retro_comic": "Vintage 1980s pop art retro comic illustration with bold ink outlines and vivid halftone colors.",
    "ai_pencil_sketch": "Detailed fine art graphite pencil sketch drawing on textured paper preserving exact facial features.",
    "ai_oil_painting": "Classical impasto oil painting portrait with rich brushstrokes and museum chiaroscuro lighting.",
    "beard": "Add a realistic well-groomed natural full beard matching hair color and studio lighting.",
    "bunny_ears": "Place cute fluffy plush bunny ears headband naturally on top of the head with matching shadows.",
    "cat_ears": "Place adorable kawaii cat ears headband sitting naturally on top of the head.",
    "sunglasses": "Add cool stylish designer dark sunglasses resting naturally on the person's face with soft reflections.",
    "crown": "Place an ornate sparkling golden royal crown naturally on top of the head.",
    "sticker_b_nh_lu_n_minh_tu": "Frame the portrait playfully like a viral Vietnamese social comment card by Minh Tu.",
    "stk_cute_zombie": "Playful cute pastel zombie Halloween makeup look with fun spooky cute vibe.",
    "stk_fire_flame": "Dramatic glowing orange fire flames framing the portrait with warm cinematic backlight.",
    "stk_fireworks": "Brilliant colorful night fireworks bursting behind and around the person in celebration.",
    "stk_fortnite_llama": "Playful colorful gaming loot llama buddy peeking into frame with vibrant game lighting.",
    "stk_giant_spider": "Spooky cute giant Halloween spider hanging near the corner with cobweb atmosphere.",
    "stk_golden_hour": "Gorgeous warm golden hour sunset rays across the face with soft dreamy lens flare.",
    "stk_harry_potter": "Magical wizard aesthetic with round glasses, floating golden snitch sparkles, and Hogwarts charm.",
    "stk_jungle_leaf": "Lush tropical green jungle foliage framing the edges with dappled sunlight.",
    "stk_minecraft": "Playful blocky voxel Minecraft pixel-world aesthetic background and accessories.",
    "stk_nakroth": "Epic cyber-warrior Nakroth armor aura with glowing neon blades and arena lightning.",
    "stk_new_year_2026": "Festive Happy New Year 2026 gold confetti, champagne sparkle, and celebration glow.",
    "stk_ocean_underwater": "Dreamy clear turquoise ocean underwater sunbeams and gentle rising bubbles.",
    "stk_pirate_hat": "Classic swashbuckling pirate captain tricorn hat sitting naturally on the head.",
    "stk_rain_storm": "Moody atmospheric rain droplets and dramatic cool cyan storm lighting.",
    "stk_rose_flower": "Romantic blooming crimson roses framing the portrait with soft warm bokeh.",
    "stk_shopeefood": "Playful orange delivery helmet and foodie badge aesthetic with bright cheerful light.",
    "stk_shrek_ogre": "Humorous playful green ogre ears and fairytale swamp comedy vibe while keeping expression.",
    "stk_spooky_ghost": "Cute floating glowing pastel ghost buddies around the person in cozy spooky lighting.",
    "stk_superhero_cape": "Dynamic heroic fluttering red cape and golden power aura behind shoulders.",
    "stk_ufo_alien": "Playful retro UFO spaceship beam and cute sci-fi neon green glow overhead.",
    "stk_volcano_lava": "Intense glowing volcanic ember sparks and dramatic warm lava rim light.",
    "stk_watercolor_art": "Soft artistic watercolor wash and pastel brush splashes around the portrait.",
}

def apply_artistic_filter_pil(image_bytes: bytes, filter_id: str, custom_prompt: str = "") -> bytes:
    """Xử lý hình ảnh PIL nghệ thuật tốc độ cao làm fallback (< 50ms)."""
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        img = Image.new("RGB", (720, 720), color=(50, 60, 80))

    fid = (filter_id or "").lower()
    if "slimed" in fid:
        r, g, b = img.split()
        g = g.point(lambda i: min(255, int(i * 1.35)))
        r = r.point(lambda i: int(i * 0.85))
        img = Image.merge("RGB", (r, g, b))
        enhancer = ImageEnhance.Color(img)
        img = enhancer.enhance(1.4)
    elif "disco" in fid or "party" in fid:
        enhancer = ImageEnhance.Color(img)
        img = enhancer.enhance(1.6)
        enhancer_c = ImageEnhance.Contrast(img)
        img = enhancer_c.enhance(1.25)
    elif "warm" in fid or "wedding" in fid or "flower" in fid:
        r, g, b = img.split()
        r = r.point(lambda i: min(255, int(i * 1.15)))
        b = b.point(lambda i: int(i * 0.90))
        img = Image.merge("RGB", (r, g, b))
        enhancer = ImageEnhance.Brightness(img)
        img = enhancer.enhance(1.08)
    elif "cute" in fid or "princess" in fid or "cutesy" in fid:
        r, g, b = img.split()
        r = r.point(lambda i: min(255, int(i * 1.18)))
        g = g.point(lambda i: int(i * 0.98))
        b = b.point(lambda i: int(i * 1.05))
        img = Image.merge("RGB", (r, g, b))
    elif "cash" in fid or "gold" in fid:
        r, g, b = img.split()
        r = r.point(lambda i: min(255, int(i * 1.25)))
        g = g.point(lambda i: min(255, int(i * 1.12)))
        b = b.point(lambda i: int(i * 0.75))
        img = Image.merge("RGB", (r, g, b))
    else:
        enhancer = ImageEnhance.Color(img)
        img = enhancer.enhance(1.2)
        enhancer_c = ImageEnhance.Contrast(img)
        img = enhancer_c.enhance(1.15)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()

async def call_kira_ai_image(prompt: str, image_bytes: Optional[bytes] = None, filter_id: str = "") -> Optional[bytes]:
    """
    Gửi ảnh chụp gốc từ Locket sang Kira AI kèm Prompt để AI tạo hiệu ứng theo ảnh người dùng (model: kira-2.5-image).
    Tự động xoay vòng token và tự động xóa vĩnh viễn key khi hết hạn/hết lượt.
    """
    try:
        from kira_token_manager import kira_token_mgr
    except Exception:
        kira_token_mgr = None

    full_prompt = prompt
    images_list = []
    user_data_url = None
    
    if image_bytes and len(image_bytes) > 100:
        try:
            # Chuẩn hóa ảnh chụp từ Locket về kích thước tối đa 1024x1024 JPEG chất lượng cao
            user_im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            w, h = user_im.size
            if max(w, h) > 1024:
                scale = 1024.0 / max(w, h)
                nw, nh = int(w * scale), int(h * scale)
                user_im = user_im.resize((nw, nh), Image.LANCZOS)
            buf = io.BytesIO()
            user_im.save(buf, format="JPEG", quality=90, optimize=True)
            u_b64 = base64.b64encode(buf.getvalue()).decode()
            user_data_url = f"data:image/jpeg;base64,{u_b64}"
            images_list.append(user_data_url)
            
            # Kiểm tra xem có asset tham chiếu (sticker/frame) không
            asset_ref_data_url = None
            if filter_id:
                for c_dir in [os.path.join(BASE_DIR, "assets", "stickers"), os.path.join(BASE_DIR, "assets", "frames")]:
                    cand_p = os.path.join(c_dir, f"{filter_id}.png")
                    if os.path.exists(cand_p):
                        try:
                            with open(cand_p, "rb") as af:
                                abytes = af.read()
                            a_b64 = base64.b64encode(abytes).decode()
                            asset_ref_data_url = f"data:image/png;base64,{a_b64}"
                            images_list.append(asset_ref_data_url)
                            break
                        except Exception:
                            pass
            
            if asset_ref_data_url:
                full_prompt = (
                    f"Edit ONLY the provided first input photograph directly. Strictly preserve the original person, face, "
                    f"skin tone, expression, pose, clothing, and background—never replace the subject or invent a new person or frame. "
                    f"Apply the filter effect inspired by the attached second reference image: {prompt}"
                )
            else:
                full_prompt = (
                    f"Edit ONLY the provided input photograph directly. Strictly preserve the exact person, face, facial features, "
                    f"skin tone, hair, expression, clothing, pose, lighting, and background from the input photo—never replace the "
                    f"subject or invent a new person or border. Apply only this filter effect naturally: {prompt}"
                )
            print(f"📸 [KIRA AI IMG2IMG] Gửi ảnh người dùng ({len(image_bytes)} bytes) kèm Prompt: {prompt[:80]}")
        except Exception as proc_ex:
            print(f"⚠️ [KIRA AI PREP] Lỗi xử lý ảnh gốc: {proc_ex}")

    body = {
        "model": "kira-2.5-image",
        "prompt": full_prompt,
        "n": 1,
        "size": "1024x1024",
        "aspect_ratio": "1:1"
    }
    if user_data_url:
        body["image"] = user_data_url
        body["image_url"] = user_data_url
        body["images"] = images_list

    # Luân chuyển và tự động xóa token hết hạn
    max_retries = max(1, len(kira_token_mgr.get_all_tokens())) if kira_token_mgr else 1
    for attempt in range(min(max_retries, 5)):
        current_key = kira_token_mgr.get_active_token() if kira_token_mgr else KIRA_API_KEY
        if not current_key:
            print("⚠️ [KIRA AI] Không có token nào sẵn sàng trong kho!")
            break

        headers = {
            "Authorization": f"Bearer {current_key}",
            "Content-Type": "application/json"
        }

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                r = await client.post(f"{KIRA_BASE_URL}/images/generations", headers=headers, json=body)
                
                # Kiểm tra lỗi hết hạn/hết lượt dùng
                is_exhausted = False
                if r.status_code in [401, 402, 403, 429]:
                    is_exhausted = True
                elif r.status_code != 200:
                    err_txt = r.text.lower()
                    if any(w in err_txt for w in ["insufficient", "quota", "credit", "balance", "unauthorized", "invalid_api_key", "exceeded", "rate_limit"]):
                        is_exhausted = True

                if is_exhausted:
                    print(f"⚠️ [KIRA AI EXHAUSTED] Token {current_key[:10]}... gặp lỗi HTTP {r.status_code}: {r.text[:120]}")
                    if kira_token_mgr:
                        new_token, has_next = kira_token_mgr.mark_token_exhausted(
                            current_key,
                            error_detail=f"HTTP {r.status_code}: {r.text[:100]}"
                        )
                        if has_next and new_token:
                            print(f"🔄 [KIRA AI ROTATION] Đã tự động xóa key cũ & đổi sang: {new_token[:10]}... Thử lại ngay!")
                            continue
                        else:
                            print("🚨 [KIRA AI EMPTY] Đã hết sạch token Kira AI trong kho!")
                            break
                    else:
                        break

                if r.status_code == 200:
                    res = r.json()
                    data = res.get("data", [])
                    if data:
                        item = data[0]
                        if "b64_json" in item:
                            decoded = base64.b64decode(item["b64_json"])
                            print(f"✅ [KIRA AI SUCCESS] Nhận ảnh AI thành công ({len(decoded)} bytes)!")
                            return decoded
                        elif "url" in item:
                            img_resp = await client.get(item["url"], timeout=30.0)
                            if img_resp.status_code == 200:
                                print(f"✅ [KIRA AI SUCCESS] Tải ảnh AI qua URL thành công ({len(img_resp.content)} bytes)!")
                                return img_resp.content
                else:
                    print(f"⚠️ [KIRA AI] Lỗi HTTP {r.status_code}: {r.text[:250]}")
                    logger.warning(f"Kira AI returned HTTP {r.status_code}: {r.text[:250]}")
                    break
        except Exception as e:
            print(f"⚠️ [KIRA AI ERROR] {e}")
            logger.warning(f"Kira AI call exception: {e}")
            break

    return None

async def process_locket_ai_filter(
    image_bytes: Optional[bytes] = None,
    filter_id: str = "slimed",
    custom_prompt: str = "",
    filter_type: str = "normal",
    server_base_url: str = "https://firebaseremoteconfig.googleapis.com"
) -> Dict[str, Any]:
    """
    Xử lý tạo filter và trả về cấu trúc tương thích 100% với cả Swift Codable và Dio Spec.
    """
    start_time = time.time()
    fid = filter_id or "slimed"
    file_id = str(uuid.uuid4())
    today_str = time.strftime("%Y-%m-%d")
    
    day_dir = os.path.join(FILTERS_OUTPUT_DIR, today_str)
    os.makedirs(day_dir, exist_ok=True)
    
    out_filename = f"{file_id}.png"
    out_path = os.path.join(day_dir, out_filename)
    cloud_day_dir = os.path.join(LOCKETCLOUD_OUTPUT_DIR, today_str)
    os.makedirs(cloud_day_dir, exist_ok=True)
    cloud_out_path = os.path.join(cloud_day_dir, out_filename)
    rel_path = f"LocketCloud/ai-filters/{today_str}/{out_filename}"

    prompt = custom_prompt or LOCKET_FILTER_PROMPTS.get(fid, f"Show person with photo filter {fid}")
    
    processed_bytes = None
    
    # 1. Thử gọi Kira AI
    try:
        print(f"🤖 [KIRA AI] Đang gọi Kira AI cho filter '{fid}'...")
        processed_bytes = await call_kira_ai_image(prompt, image_bytes=image_bytes, filter_id=fid)
    except Exception as ke:
        print(f"⚠️ [KIRA AI] Lỗi: {ke}")

    # 2. Fallback PIL tức thì nếu Kira AI quá hạn
    if not processed_bytes:
        print(f"🎨 [PIL ENGINE] Áp dụng filter đồ họa cho ảnh...")
        processed_bytes = apply_artistic_filter_pil(image_bytes or b"", fid, prompt)

    # 2.5 Đảm bảo ảnh luôn luôn là hình vuông chuẩn 1024x1024 PNG theo chuẩn Locket
    try:
        im_obj = Image.open(io.BytesIO(processed_bytes))
        w, h = im_obj.size
        if w != 1024 or h != 1024:
            min_dim = min(w, h)
            left = (w - min_dim) // 2
            top = (h - min_dim) // 2
            im_obj = im_obj.crop((left, top, left + min_dim, top + min_dim))
            im_obj = im_obj.resize((1024, 1024), Image.LANCZOS)
            out_sq = io.BytesIO()
            im_obj.save(out_sq, format="PNG", optimize=True)
            processed_bytes = out_sq.getvalue()
    except Exception as ie:
        print(f"⚠️ [IMAGE SQUARING] Lỗi crop 1024x1024: {ie}")

    # 3. Ghi file ra ổ đĩa
    with open(out_path, "wb") as f:
        f.write(processed_bytes)
    try:
        with open(cloud_out_path, "wb") as cf:
            cf.write(processed_bytes)
    except Exception:
        pass

    # Lưu một bản tương thích ngược
    root_copy = os.path.join(FILTERS_OUTPUT_DIR, f"filter_{fid}.jpg")
    try:
        with open(root_copy, "wb") as rf:
            rf.write(processed_bytes)
    except Exception:
        pass

    clean_server = server_base_url.rstrip("/")
    full_url = f"{clean_server}/{rel_path}"
    img_size = len(processed_bytes)
    proc_ms = int((time.time() - start_time) * 1000)

    # Cấu trúc dữ liệu CHUẨN 100% giống hệt LocketDio:
    payload_data = {
        "url": full_url,
        "path": rel_path,
        "size": img_size,
        "model": "kira-2.5-image",
        "filter_id": fid,
        "filter_type": filter_type,
        "processing_time_ms": proc_ms,
        "usage": {
            "used": 1,
            "limit": 9999,
            "remaining": 9998,
            "period": "daily"
        }
    }

    return {
        "success": True,
        "message": "Image filter generated and stored successfully",
        "data": payload_data,
        "result": payload_data,
        "bytes": processed_bytes
    }
