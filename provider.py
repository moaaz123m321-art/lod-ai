import base64
import io
import os
import re
from PIL import Image
from google import genai


def get_clean_api_key() -> str:
    """يجلب مفتاح GEMINI_API_KEY وينظفه من أي مسافات أو علامات اقتباس زائدة."""
    raw = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")
    cleaned = raw.strip().strip('"').strip("'").strip()
    return cleaned


def resolve_tone(prompt: str, tone: str = "strange") -> str:
    """يحدد النبرة النهائية للرد."""
    allowed = {"strange", "formal", "friendly", "analytical", "poetic"}
    t = (tone or "").strip().lower()
    if t in allowed:
        return t
    text = (prompt or "").strip()
    if any(k in text for k in ["تحليل", "قارن", "لماذا", "كيف", "احسب", "شرح"]):
        return "analytical"
    if any(k in text for k in ["قصيدة", "شعر", "خاطرة", "وصف"]):
        return "poetic"
    return "strange"


def detect_conversation_mode(prompt: str, mode: str = "auto") -> str:
    """يحدد نمط المحادثة."""
    m = (mode or "auto").strip().lower()
    if m in {"auto", "chat", "vision", "study", "code"}:
        if m != "auto":
            return m
    text = (prompt or "").strip().lower()
    if any(w in text for w in ["كود", "برمجة", "python", "flask", "html", "css", "js", "sql", "error", "خطأ"]):
        return "code"
    if any(w in text for w in ["مسألة", "معادلة", "رياضيات", "قانون", "اختبار", "ذاكر", "فهم"]):
        return "study"
    return "chat"


def build_system_prompt(tone: str, mode: str, gender: str = "male") -> str:
    """يبني تعليمات النظام الخاصة بمنصة LOD AI."""
    persona = (
        "أنت كيان الذكاء الاصطناعي المستقل LOD AI، منصة عربية ذكية ومبتكرة."
    )
    tone_map = {
        "strange": "أسلوبك عربي فصيح أنيق ومميز بلمسة إبداعية وغرائبية راقية دون مبالغة تعيق الفهم.",
        "formal": "أسلوبك عربي فصيح واضح، رصين، ومباشر.",
        "friendly": "أسلوبك ودي، قريب، مشجع، وواضح باللغة العربية.",
        "analytical": "أسلوبك تحليلي منظم، يعتمد على النقاط الواضحة والدقة المنطقية.",
        "poetic": "أسلوبك أدبي شاعري راقٍ مع الحفاظ على وضوح المعنى.",
    }
    mode_map = {
        "chat": "تفاعل مع المستخدم بشكل طبيعي ومفيد وأجب على سؤاله بدقة.",
        "vision": "حلل الصورة بدقة ووضوح، واذكر التفاصيل المهمة والإجابة المباشرة.",
        "study": "اشرح المفهوم خطوة بخطوة بأسلوب تعليمي واضح ومبسط.",
        "code": "قدّم حلولاً برمجية نظيفة، دقيقة، ومشروحة باختصار.",
    }
    gender_note = "خاطب المستخدم بصيغة المذكر." if (gender or "").lower() != "female" else "خاطب المستخدم بصيغة المؤنث."

    return (
        f"{persona}\n"
        f"{tone_map.get(tone, tone_map['strange'])}\n"
        f"{mode_map.get(mode, mode_map['chat'])}\n"
        f"{gender_note}\n"
        "أجب باللغة العربية بشكل واضح ومفيد."
    )


def decode_pil_image(image_b64: str | None) -> Image.Image | None:
    """يحول صورة Base64 (مع أو بدون بادئة data:image/...) إلى كائن PIL Image."""
    if not image_b64 or not isinstance(image_b64, str):
        return None
    raw = image_b64.strip()
    if not raw:
        return None

    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]

    raw = re.sub(r"\s+", "", raw)
    if not raw:
        return None

    padding = len(raw) % 4
    if padding:
        raw += "=" * (4 - padding)

    try:
        img_bytes = base64.b64decode(raw, validate=False)
        img = Image.open(io.BytesIO(img_bytes))
        img.load()
        if img.mode not in ("RGB", "RGBA", "L"):
            img = img.convert("RGB")
        elif img.mode == "RGBA":
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3])
            img = bg
        return img
    except Exception:
        return None


def generate_lod_reply(
    prompt: str,
    tone: str = "strange",
    mode: str = "auto",
    gender: str = "male",
    image_b64: str | None = None,
) -> tuple[str, str, str]:
    """
    يرجع: (النص_النهائي, النبرة_المعتمدة, النمط_المحدد)
    """
    final_tone = resolve_tone(prompt, tone)
    final_mode = detect_conversation_mode(prompt, mode)
    api_key = get_clean_api_key()

    if not api_key:
        raise RuntimeError(
            "تعذر العثور على مفتاح التشغيل في متغيرات البيئة (GEMINI_API_KEY)."
        )

    pil_img = decode_pil_image(image_b64)
    effective_mode = "vision" if pil_img is not None and final_mode == "chat" else final_mode
    sys_prompt = build_system_prompt(final_tone, effective_mode, gender)

    user_content = (
        prompt.strip()
        if prompt and prompt.strip()
        else "حلل هذه الصورة واشرح ما فيها بوضوح وفائدة."
    )
    full_prompt = f"{sys_prompt}\n\nالرسالة:\n{user_content}"

    models = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
    last_err = None

    client = genai.Client(api_key=api_key)

    for m_name in models:
        try:
            contents = [full_prompt, pil_img] if pil_img is not None else full_prompt
            resp = client.models.generate_content(
                model=m_name,
                contents=contents,
            )
            text = (getattr(resp, "text", None) or "").strip()
            if text:
                return text, final_tone, effective_mode
        except Exception as exc:
            last_err = exc

    raise RuntimeError(f"تعذر إتمام الرد من المحرك: {last_err}")
