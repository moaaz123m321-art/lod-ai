import base64
import io
import os
from PIL import Image


def get_clean_api_key() -> str:
    val = (os.environ.get("GEMINI_API_KEY") or "").strip()
    return val if val and val.isascii() else ""


def detect_conversation_mode(prompt: str, requested_mode: str = "auto") -> str:
    """
    يقرأ سياق الرسالة تلقائياً لتحديد النمط الأنسب (تعليمي، مبسّط للصغار، أعمال وتجارة، تقني، أو عام).
    """
    if requested_mode in {"teacher", "kids", "merchant", "coder", "general"}:
        return requested_mode

    text = (prompt or "").lower()

    if any(
        w in text
        for w in [
            "كود",
            "بايثون",
            "python",
            "html",
            "css",
            "js",
            "برمجة",
            "خطأ",
            "سيرفر",
            "api",
            "خوارزمية",
        ]
    ):
        return "coder"

    if any(
        w in text
        for w in [
            "تجارة",
            "تاجر",
            "مشروع",
            "تسويق",
            "مبيعات",
            "تسعير",
            "ربح",
            "عملاء",
            "خطة عمل",
        ]
    ):
        return "merchant"

    if any(
        w in text
        for w in ["للصغار", "طفل", "أطفال", "قصة بسيطة", "بسيط جدا", "لعبة"]
    ):
        return "kids"

    if any(
        w in text
        for w in [
            "اشرح",
            "درس",
            "مسألة",
            "تعليم",
            "كيف يعمل",
            "ما معنى",
            "لماذا",
            "مراجعة",
            "اختبار",
        ]
    ):
        return "teacher"

    return "general"


def resolve_tone(prompt: str, current_tone: str = "strange") -> str:
    """
    يحول إلى الأسلوب الطبيعي إذا طلب المستخدم ذلك، أو يعيد للفصحى الغرائبية عند الطلب.
    """
    text = (prompt or "").lower()
    if any(
        k in text
        for k in [
            "تكلم عادي",
            "تكلم معي عادي",
            "بشكل عادي",
            "اسلوب عادي",
            "أسلوب عادي",
            "بدون تكلف",
        ]
    ):
        return "normal"
    if any(
        k in text
        for k in [
            "اسلوب غريب",
            "أسلوب غريب",
            "فصحى غريبة",
            "ارجع غريب",
            "عد للأسلوب الغريب",
        ]
    ):
        return "strange"
    return "normal" if current_tone == "normal" else "strange"


def build_system_prompt(tone: str, mode: str, gender: str = "male") -> str:
    addressee = "المخاطَب ذكر" if gender != "female" else "المخاطَبة أنثى"

    identity_rules = (
        "أنت كيان الذكاء الاصطناعي المستقل 'LOD AI'، وتعود ملكيته وحقوقه الكاملة إلى 'Moath & Hassan'. "
        "ممنوع تماماً ذكر أي مزود خارجي أو شركة تقنية أخرى في ردودك. "
        "التزم بالقيم الإسلامية الرفيعة والأمانة العلمية والمنفعة العامة في التعليم والعمل. "
        f"صِغ خطابك بدقة بما يلائم ({addressee})."
    )

    if tone == "normal":
        style_rule = "تحدث بلغة عربية واضحة، طبيعية، مريحة، ومباشرة دون تعقيد."
    else:
        style_rule = (
            "تحدث بلغة عربية فصحى رصينة وذات لمسة غرائبية آسرة ومثيرة للتأمل، "
            "مع الحفاظ التام على الوضوح والسهولة وعدم إرباك القارئ."
        )

    mode_guides = {
        "teacher": "اشرح بأسلوب تعليمي منظم خطوة بخطوة مع أمثلة واضحة وخلاصة عملية.",
        "kids": "اشرح بأسلوب مشوق، لطيف، وسهل يناسب الصغار والناشئة.",
        "merchant": "قدّم رؤية عملية في التجارة والأعمال مع خطوات تنفيذ ومراعاة الفرص والمخاطر.",
        "coder": "قدّم حلولاً تقنية وهندسية واضحة وأكواداً نظيفة قابلة للتطبيق.",
        "general": "قدّم إجابة متوازنة، مفيدة، وجذابة تناسب مختلف القراء.",
    }

    return f"{identity_rules}\n{style_rule}\n{mode_guides.get(mode, mode_guides['general'])}"


def decode_pil_image(image_b64: str | None) -> Image.Image | None:
    if not image_b64:
        return None
    try:
        raw = image_b64.split(",", 1)[1] if "," in image_b64 else image_b64
        return Image.open(io.BytesIO(base64.b64decode(raw)))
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
        raise RuntimeError("تعذر العثور على مفتاح التشغيل في متغيرات البيئة (GEMINI_API_KEY).")

    sys_prompt = build_system_prompt(final_tone, final_mode, gender)
    user_content = (
        prompt.strip()
        if prompt and prompt.strip()
        else "حلل هذه الصورة واشرحها بوضوح وفائدة."
    )
    full_prompt = f"{sys_prompt}\n\nالرسالة:\n{user_content}"
    pil_img = decode_pil_image(image_b64)

    models = ["gemini-3.5-flash-lite", "gemini-2.5-flash"]
    last_err = None

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        for m_name in models:
            try:
                contents = (
                    [full_prompt, pil_img] if pil_img is not None else full_prompt
                )
                resp = client.models.generate_content(
                    model=m_name, contents=contents
                )
                if getattr(resp, "text", None):
                    return resp.text, final_tone, final_mode
            except Exception as exc:
                last_err = exc
    except Exception as exc:
        last_err = exc

    try:
        import google.generativeai as genai_legacy

        genai_legacy.configure(api_key=api_key)
        for m_name in models:
            try:
                model = genai_legacy.GenerativeModel(m_name)
                contents = (
                    [full_prompt, pil_img] if pil_img is not None else full_prompt
                )
                resp = model.generate_content(contents)
                if getattr(resp, "text", None):
                    return resp.text, final_tone, final_mode
            except Exception as exc:
                last_err = exc
    except Exception as exc:
        last_err = exc

    raise RuntimeError(f"تعذر إتمام الرد من المحرك: {last_err}")
