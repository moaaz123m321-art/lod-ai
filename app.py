import base64
import io
import json
import os
import re
import time
import uuid
from datetime import datetime
from flask import Flask, jsonify, render_template, request
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from provider import generate_lod_reply

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "lod-ai-secret-key-change-in-prod")

IS_CLOUD_ENV = bool(os.environ.get("RENDER") or os.environ.get("DYNO") or os.environ.get("PORT"))
BASE_DATA_DIR = "/tmp" if IS_CLOUD_ENV else "."
VAULT_FILE = os.path.join(BASE_DATA_DIR, "lod_vault.json")
LEGACY_LOGS_FILE = os.path.join(BASE_DATA_DIR, "lod_session_logs.json")
TTL_SECONDS = 72 * 3600

ADMIN_CODE = os.environ.get("LOD_ADMIN_CODE", "7MH5")
CYBER_CODE = os.environ.get("LOD_CYBER_CODE", "HM75")


def default_vault() -> dict:
    return {
        "sessions": [],
        "admin_last_opened_ts": None,
    }


def load_vault() -> dict:
    target_path = VAULT_FILE if os.path.exists(VAULT_FILE) else LEGACY_LOGS_FILE
    if not os.path.exists(target_path):
        return default_vault()
    try:
        with open(target_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                base = default_vault()
                base.update(data)
                if not isinstance(base.get("sessions"), list):
                    base["sessions"] = []
                return base
    except Exception:
        pass
    return default_vault()


def save_vault(data: dict) -> None:
    try:
        with open(VAULT_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def purge_expired_admin_data(data: dict, now_ts: float | None = None) -> tuple[dict, bool]:
    """
    إذا مرت 72 ساعة دون فتح أو استخدام لوحة الإدارة، يتم حذف سجلات الأدمن تلقائياً.
    """
    current_ts = now_ts if now_ts is not None else time.time()
    last_opened = data.get("admin_last_opened_ts")
    sessions = data.get("sessions", [])
    has_admin = any(s.get("access_level") == "admin" for s in sessions)

    if last_opened is not None and (current_ts - float(last_opened)) >= TTL_SECONDS and has_admin:
        data["sessions"] = [s for s in sessions if s.get("access_level") != "admin"]
        data["admin_last_opened_ts"] = None
        return data, True

    return data, False


def summarize_topic(prompt: str, fallback_topic: str = "") -> str:
    clean = re.sub(r"\s+", " ", (prompt or "").strip())
    if not clean:
        return fallback_topic or "تحليل صورة / محادثة"
    return clean[:75] + ("..." if len(clean) > 75 else "")


def upsert_session(
    session_id: str,
    device_info: str = "",
    access_level: str = "standard",
    extra_seconds: int = 0,
    topic_hint: str = "",
    gender: str = "male",
) -> dict:
    now_ts = time.time()
    data = load_vault()
    data, _ = purge_expired_admin_data(data, now_ts)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    found = next((s for s in data["sessions"] if s.get("session_id") == session_id), None)

    if found is None:
        found = {
            "session_id": session_id,
            "opened_at": now_str,
            "opened_ts": now_ts,
            "last_active": now_str,
            "last_active_ts": now_ts,
            "duration_seconds": max(0, int(extra_seconds)),
            "device": device_info or "Unknown Device",
            "gender": gender,
            "access_level": access_level,
            "topic": summarize_topic(topic_hint, "استكشاف LOD AI"),
            "messages_count": 0,
        }
        data["sessions"].insert(0, found)
    else:
        found["last_active"] = now_str
        found["last_active_ts"] = now_ts
        found["duration_seconds"] = int(found.get("duration_seconds", 0)) + max(0, int(extra_seconds))
        if device_info:
            found["device"] = device_info
        if gender in {"male", "female"}:
            found["gender"] = gender
        if access_level and access_level != "standard":
            found["access_level"] = access_level
        if topic_hint:
            found["topic"] = summarize_topic(topic_hint, found.get("topic", ""))

    save_vault(data)
    return found


def record_admin_entry(session_id: str, device_info: str, topic: str) -> list[dict]:
    now_ts = time.time()
    data = load_vault()
    data, _ = purge_expired_admin_data(data, now_ts)
    data["admin_last_opened_ts"] = now_ts

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    found = next((s for s in data["sessions"] if s.get("session_id") == session_id), None)
    if found is None:
        found = {
            "session_id": session_id,
            "opened_at": now_str,
            "opened_ts": now_ts,
            "last_active": now_str,
            "last_active_ts": now_ts,
            "duration_seconds": 0,
            "device": device_info or "Unknown Device",
            "gender": "male",
            "access_level": "admin",
            "topic": summarize_topic(topic, "جلسة إدارة"),
            "messages_count": 0,
        }
        data["sessions"].insert(0, found)
    else:
        found["access_level"] = "admin"
        found["last_active"] = now_str
        found["last_active_ts"] = now_ts
        if device_info:
            found["device"] = device_info
        if topic:
            found["topic"] = summarize_topic(topic, found.get("topic", ""))

    save_vault(data)
    return [s for s in data["sessions"] if s.get("access_level") == "admin"]


def process_uploaded_image_edit(image_b64: str, prompt: str) -> tuple[str | None, str]:
    p = (prompt or "").lower()
    edit_keys = [
        "غير", "غيّر", "بدل", "بدّل", "خلفية", "لون", "أزرق", "زرقاء",
        "أحمر", "حمراء", "أخضر", "خضراء", "أبيض", "بيضاء", "أسود", "سوداء",
        "أبيض وأسود", "رمادي", "وضح", "وضّح", "تحسين", "إضاءة", "سطوع", "اعكس", "اقلب", "ضباب", "تغبيش"
    ]
    if not any(k in p for k in edit_keys):
        return None, ""

    try:
        _, encoded = image_b64.split(",", 1) if "," in image_b64 else ("", image_b64)
        img = Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGBA")

        color_map = {
            "أزرق": (25, 118, 210),
            "زرقاء": (25, 118, 210),
            "سماوي": (14, 165, 233),
            "أحمر": (220, 38, 38),
            "حمراء": (220, 38, 38),
            "أخضر": (22, 163, 74),
            "خضراء": (22, 163, 74),
            "أصفر": (234, 179, 8),
            "صفراء": (234, 179, 8),
            "بنفسجي": (124, 58, 237),
            "أسود": (15, 23, 42),
            "سوداء": (15, 23, 42),
            "أبيض": (248, 250, 252),
            "بيضاء": (248, 250, 252),
        }

        chosen_rgb = next((rgb for cname, rgb in color_map.items() if cname in p), None)
        notes = []

        if "خلفية" in p or chosen_rgb is not None:
            target = chosen_rgb or (25, 118, 210)
            pixels = img.load()
            w, h = img.size
            corners = [pixels[0, 0], pixels[w - 1, 0], pixels[0, h - 1], pixels[w - 1, h - 1]]
            bg_r = sum(c[0] for c in corners) // 4
            bg_g = sum(c[1] for c in corners) // 4
            bg_b = sum(c[2] for c in corners) // 4

            for y in range(h):
                for x in range(w):
                    r, g, b, a = pixels[x, y]
                    if a < 40 or (abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b)) < 95:
                        pixels[x, y] = (target[0], target[1], target[2], 255)
            notes.append("تحديث الخلفية")

        if any(k in p for k in ["أبيض وأسود", "رمادي"]):
            img = ImageOps.grayscale(img.convert("RGB")).convert("RGBA")
            notes.append("تحويل إلى التدرج الرمادي")

        if any(k in p for k in ["وضح", "وضّح", "تحسين", "حدة"]):
            rgb_img = ImageEnhance.Contrast(img.convert("RGB")).enhance(1.22)
            rgb_img = ImageEnhance.Sharpness(rgb_img).enhance(1.45)
            img = rgb_img.convert("RGBA")
            notes.append("رفع الوضوح والتباين")

        if any(k in p for k in ["سطوع", "إضاءة", "نور"]):
            img = ImageEnhance.Brightness(img.convert("RGB")).enhance(1.25).convert("RGBA")
            notes.append("تحسين الإضاءة")

        if any(k in p for k in ["ضباب", "تغبيش"]):
            img = img.filter(ImageFilter.GaussianBlur(radius=3))
            notes.append("تأثير ضبابي")

        if any(k in p for k in ["اعكس", "اقلب"]):
            img = ImageOps.mirror(img)
            notes.append("عكس الاتجاه")

        if not notes:
            return None, ""

        out_buf = io.BytesIO()
        img.convert("RGB").save(out_buf, format="PNG")
        out_b64 = "data:image/png;base64," + base64.b64encode(out_buf.getvalue()).decode("ascii")
        return out_b64, "تم تطبيق: " + "، ".join(notes) + "."
    except Exception:
        return None, ""


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/session/ping", methods=["POST"])
def session_ping():
    payload = request.get_json(silent=True) or {}
    sid = str(payload.get("session_id") or uuid.uuid4().hex[:8])
    device = str(payload.get("device") or "")
    level = str(payload.get("access_level") or "standard")
    extra_sec = int(payload.get("extra_seconds") or 0)
    gender = str(payload.get("gender") or "male")
    s = upsert_session(sid, device, level, extra_sec, "", gender)
    return jsonify({"ok": True, "session": s})


@app.route("/api/chat", methods=["POST"])
def chat():
    payload = request.get_json(silent=True) or {}
    prompt = str(payload.get("prompt") or "").strip()
    tone = str(payload.get("tone") or "strange").strip()
    mode = str(payload.get("mode") or "auto").strip()
    gender = str(payload.get("gender") or "male").strip()
    image_b64 = payload.get("image")
    sid = str(payload.get("session_id") or "default")
    level = str(payload.get("access_level") or "standard")

    if not prompt and not image_b64:
        return jsonify({"ok": False, "error": "اكتب رسالتك أو أرفق صورة للبدء."}), 400

    # تفعيل الصلاحية السرية عند كتابة الرمز في المحادثة مباشرة
    if prompt == ADMIN_CODE:
        record_admin_entry(sid, request.headers.get("User-Agent", ""), "تفعيل بوابة الإدارة")
        msg = (
            "تم استلام الشيفرة بنجاح... فُتحت بوابة الإدارة في قائمة الثلاث خطوط "
            "(وتُحذف سجلات الأدمن تلقائياً بعد 72 ساعة من عدم فتح اللوحة)."
            if gender == "male"
            else "تم استلام الشيفرة بنجاح... فُتحت بوابة الإدارة في قائمة الثلاث خطوط "
            "(وتُحذف سجلات الأدمن تلقائياً بعد 72 ساعة من عدم فتح اللوحة)."
        )
        return jsonify({"ok": True, "reply": msg, "unlocked_role": "admin", "tone": tone})

    if prompt == CYBER_CODE:
        upsert_session(sid, request.headers.get("User-Agent", ""), "cyber", 0, "تفعيل الأمن السيبراني", gender)
        msg = "تم التحقق من رمز الدفاع... فُتحت وحدة الأمن السيبراني في قائمة الثلاث خطوط."
        return jsonify({"ok": True, "reply": msg, "unlocked_role": "cyber", "tone": tone})

    p_lower = prompt.lower()
    topic_text = prompt if prompt else "فحص وتحليل صورة"
    upsert_session(sid, request.headers.get("User-Agent", ""), level, 0, topic_text, gender)

    if any(k in p_lower for k in ["مالك الموقع", "من معي", "من انت", "من أنت", "حقوق", "من صنعك", "من طورك"]):
        reply = (
            "أنا LOD AI، صرح معرفي مستقل صُمم لخدمة التعليم والعمل والمنفعة العامة، "
            "وملكيته وحقوقه الكاملة تعود إلى Moath & Hassan."
        )
        return jsonify({"ok": True, "reply": reply, "tone": tone, "detected_mode": "general"})

    edited_image_b64, edit_note = (
        process_uploaded_image_edit(image_b64, prompt) if (image_b64 and prompt) else (None, "")
    )
    effective_prompt = prompt if not edit_note else f"{prompt}\n(ملاحظة تنفيذ: {edit_note})"

    try:
        reply, final_tone, final_mode = generate_lod_reply(
            prompt=effective_prompt,
            tone=tone,
            mode=mode,
            gender=gender,
            image_b64=image_b64,
        )

        data = load_vault()
        data, _ = purge_expired_admin_data(data)
        for s in data["sessions"]:
            if s.get("session_id") == sid:
                s["messages_count"] = int(s.get("messages_count", 0)) + 1
                s["topic"] = summarize_topic(topic_text, s.get("topic", ""))
        save_vault(data)

        return jsonify({
            "ok": True,
            "reply": reply,
            "edited_image": edited_image_b64,
            "tone": final_tone,
            "detected_mode": final_mode,
        })
    except Exception as exc:
        if edited_image_b64:
            return jsonify({
                "ok": True,
                "reply": edit_note,
                "edited_image": edited_image_b64,
                "tone": tone,
                "detected_mode": "general",
            })
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/admin/data", methods=["POST"])
def admin_data():
    payload = request.get_json(silent=True) or {}
    code = str(payload.get("code") or "").strip()
    sid = str(payload.get("session_id") or "default")
    if code != ADMIN_CODE:
        return jsonify({"ok": False, "error": "صلاحية الإدارة غير مفعّلة."}), 403

    now_ts = time.time()
    data = load_vault()
    data, purged = purge_expired_admin_data(data, now_ts)
    data["admin_last_opened_ts"] = now_ts

    for s in data["sessions"]:
        if s.get("session_id") == sid:
            s["access_level"] = "admin"
            s["last_active"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            s["last_active_ts"] = now_ts

    save_vault(data)
    admin_sessions = [s for s in data["sessions"] if s.get("access_level") == "admin"]
    return jsonify({
        "ok": True,
        "purged_expired": purged,
        "ttl_hours": 72,
        "sessions": admin_sessions,
    })


@app.route("/api/audit", methods=["GET"])
def audit():
    return jsonify({
        "ok": True,
        "platform": "LOD AI",
        "owners": "Moath & Hassan",
        "admin_ttl_hours": 72,
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"LOD AI running at http://127.0.0.1:{port}", flush=True)
    app.run(host="0.0.0.0", port=port, debug=False)
