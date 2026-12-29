"""
POWER TECH - متجر قطع الكمبيوتر (Flask)
التشغيل:  pip install flask   ثم   python app.py   وافتح http://127.0.0.1:5000
"""
import html, json, os, random, secrets, threading, urllib.request
from urllib.parse import quote
from flask import (Flask, render_template, session, redirect, url_for, abort,
                   flash, request, Response, send_file)
from jinja2 import FileSystemLoader
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
DIR = os.path.dirname(os.path.abspath(__file__))


def load_env():
    """Read KEY=VALUE lines from a local .env file (never committed)."""
    path = os.path.join(DIR, ".env")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())


load_env()
DATA_DIR = os.environ.get("DATA_DIR", DIR)
PRIVATE_DIR = os.path.join(DATA_DIR, "private")
os.makedirs(PRIVATE_DIR, exist_ok=True)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=5 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax")


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("_csrf", "")
        if not sent or not secrets.compare_digest(sent.encode(), session.get("_csrf", "").encode()):
            abort(400)


app.jinja_env.globals["csrf_token"] = csrf_token


def valid_image(f):
    """Return the real extension based on file content, or None."""
    head = f.stream.read(12)
    f.stream.seek(0)
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


def load(name, default):
    try:
        with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(name, data):
    with open(os.path.join(DATA_DIR, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


from datetime import datetime
from werkzeug.utils import secure_filename

OWNER_EMAIL = os.environ.get("OWNER_EMAIL", "").strip().lower()
OWNER_NAME = os.environ.get("OWNER_NAME", "المالك")
USERS = load("users.json", {})
_owner_pw = os.environ.get("OWNER_PASSWORD", "")
# The owner account is created once, only from environment settings
if OWNER_EMAIL and len(_owner_pw) >= 8 and OWNER_EMAIL not in USERS:
    USERS[OWNER_EMAIL] = {"name": OWNER_NAME, "pw": generate_password_hash(_owner_pw)}
    save("users.json", USERS)


def get_owner_face_file():
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        fname = f"owner_face{ext}"
        if os.path.exists(os.path.join(PRIVATE_DIR, fname)):
            return fname
    return None

TICKETS = load("tickets.json", [])
CUSTOM_PRODUCTS = load("custom_products.json", [])
EDITED_PRODUCTS = load("edited_products.json", {})
DELETED_IDS = set(load("deleted_products.json", []))
DEFAULT_STAFF = [
    {"id": 1, "name": "أحمد العلي", "role": "مسؤول المبيعات", "shift": "صباحي (9ص - 5م)", "status": "active", "tasks": 18, "last_seen": "الآن"},
    {"id": 2, "name": "محمد حسن", "role": "فني فحص المستعمل", "shift": "مسائي (1م - 9م)", "status": "active", "tasks": 12, "last_seen": "قبل 5 دقائق"},
    {"id": 3, "name": "سارة خالد", "role": "الدعم الفني", "shift": "صباحي (9ص - 5م)", "status": "break", "tasks": 24, "last_seen": "قبل 18 دقيقة"},
    {"id": 4, "name": "عمر يوسف", "role": "مسؤول الشحن والتغليف", "shift": "مسائي (1م - 9م)", "status": "offline", "tasks": 9, "last_seen": "قبل ساعتين"},
]
STAFF = load("staff.json", DEFAULT_STAFF)
if not os.path.exists(os.path.join(DATA_DIR, "staff.json")):
    save("staff.json", STAFF)
ACTIVITY = load("activity.json", [])
DEFAULT_CAMERAS = [
    {"id": 1, "name": "الكاميرا الرئيسية - مدخل الفرع", "location": "المدخل", "url": ""},
]
CAMERAS = load("cameras.json", DEFAULT_CAMERAS)
if not os.path.exists(os.path.join(DATA_DIR, "cameras.json")):
    save("cameras.json", CAMERAS)


def log_activity(text_ar, text_en):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    ACTIVITY.insert(0, {"ts": ts, "ar": text_ar, "en": text_en})
    del ACTIVITY[30:]
    save("activity.json", ACTIVITY)


def is_owner():
    return bool(OWNER_EMAIL) and session.get("email", "").strip().lower() == OWNER_EMAIL

CATEGORIES = {
    "cpu": ("المعالجات", "Processors", "🧠"),
    "gpu": ("كروت الشاشة", "Graphics Cards", "🎮"),
    "ram": ("الذاكرة RAM", "Memory", "💾"),
    "ssd": ("أقراص SSD", "Storage", "⚡"),
    "mb": ("اللوحات الأم", "Motherboards", "🧩"),
    "psu": ("مزوّدات الطاقة", "Power & Cooling", "🔌"),
}

T = {
    "ar": {
        "brand": "POWER TECH",
        "home": "الرئيسية",
        "deals": "عروض اليوم",
        "popular": "الأكثر شيوعاً",
        "new": "جديد",
        "used": "المستعمل",
        "support": "الدعم الفني",
        "all": "الكل",
        "search_ph": "ابحث عن معالج، كرت شاشة، RAM...",
        "login": "تسجيل الدخول",
        "register": "إنشاء حساب",
        "logout": "خروج",
        "cart": "السلة",
        "welcome": "مرحباً،",
        "settings": "الإعدادات",
        "lang_label": "اللغة",
        "theme_label": "المظهر",
        "theme_dark": "داكن",
        "theme_light": "فاتح",
        "settings_sub": "خصص اللغة والمظهر واللون الأساسي للموقع كما يناسبك.",
        "lang_desc": "اختر لغة واجهة الموقع واتجاه العرض",
        "theme_desc": "بدّل بين الوضع الداكن والوضع الفاتح",
        "accent_label": "لون الموقع",
        "accent_desc": "اختر لون الإضاءة والأزرار المفضل لديك",
        "c_neon": "نيون سماوي",
        "c_red": "أحمر جيمينج",
        "c_green": "أخضر نيون",
        "c_orange": "برتقالي طاقة",
        "lang_other": "English",
        "lang_other_code": "en",
        "sections": "الأقسام",
        "menu": "القائمة",
        "hero_title": "أطلق قوة الجيل الجديد",
        "hero_sub": "طوّر جهازك بأحدث كروت الشاشة والمعالجات والذواكر ومزوّدات الطاقة الأصلية والمستعملة المفحوصة.",
        "shop_now": "تسوق الآن",
        "explore_deals": "استكشف العروض",
        "trending": "متوفر الآن: سلسلة RTX 5090 ومعالجات Ryzen 9000",
        "view_all": "عرض الكل",
        "sort_def": "ترتيب افتراضي",
        "sort_asc": "السعر: الأقل أولاً",
        "sort_desc": "السعر: الأعلى أولاً",
        "empty_search": "لا توجد منتجات مطابقة. جرّب كلمة بحث أخرى.",
        "add_cart": "أضف إلى السلة",
        "badge_new": "جديد",
        "badge_used": "مستعمل",
        "badge_off": "خصم",
        "sec_deals": "🔥 عروض اليوم",
        "sec_pop": "⭐ الأكثر شيوعاً",
        "sec_new": "✨ المنتجات الجديدة",
        "sec_used": "♻️ قسم المستعمل",
        "used_title": "قسم المستعمل - فحص كامل وضمان 30 يوماً",
        "search_res": "نتائج البحث",
        "cond_label": "حالة المنتج:",
        "used_b1": "تم فحص القطعة بالكامل قبل العرض",
        "used_b2": "ضمان 30 يوماً على المنتج المستعمل",
        "used_b3": "إمكانية الإرجاع خلال 7 أيام",
        "new_b1": "منتج جديد بالكرتونة الأصلية",
        "new_b2": "ضمان سنة كاملة من الوكيل",
        "new_b3": "شحن سريع خلال 2-4 أيام",
        "cart_title": "سلة المشتريات",
        "th_prod": "المنتج",
        "th_price": "السعر",
        "th_qty": "الكمية",
        "th_total": "المجموع",
        "remove": "حذف",
        "total": "الإجمالي:",
        "checkout": "إتمام الطلب",
        "cart_empty": "سلتك فارغة. اختر قطعة وأضفها هنا.",
        "browse": "تصفح المنتجات",
        "login_title": "تسجيل الدخول",
        "reg_title": "إنشاء حساب جديد",
        "name": "الاسم",
        "email": "البريد الإلكتروني",
        "pw": "كلمة المرور",
        "login_btn": "دخول",
        "reg_btn": "إنشاء الحساب",
        "no_acc": "ليس لديك حساب؟",
        "create_acc": "أنشئ حساباً",
        "has_acc": "لديك حساب؟",
        "sign_in": "سجّل الدخول",
        "sup_title": "الدعم الفني وخدمة العملاء",
        "call_us": "اتصل بنا",
        "mail_us": "البريد",
        "hours": "ساعات العمل",
        "hours_val": "يومياً 9 ص - 9 م",
        "faq": "الأسئلة الشائعة",
        "faq1_q": "كم تستغرق مدة الشحن؟",
        "faq1_a": "من 2 إلى 4 أيام عمل حسب مدينتك.",
        "faq2_q": "هل المنتجات المستعملة مضمونة؟",
        "faq2_a": "نعم، كل قطعة مستعملة تُفحص ولها ضمان 30 يوماً.",
        "faq3_q": "كيف أرجع منتجاً؟",
        "faq3_a": "خلال 7 أيام من الاستلام بحالته الأصلية، تواصل معنا عبر النموذج.",
        "faq4_q": "كيف أعرف أن القطعة تتوافق مع جهازي؟",
        "faq4_a": "أرسل لنا مواصفات جهازك وسيساعدك فريق الدعم الفني في الاختيار.",
        "sup_form": "أرسل طلب دعم",
        "issue_type": "نوع المشكلة",
        "opt1": "استفسار عن منتج",
        "opt2": "مشكلة فنية",
        "opt3": "طلب إرجاع",
        "opt4": "مشكلة في الطلب",
        "msg": "الرسالة",
        "send": "إرسال",
        "footer_note": "متجر قطع الكمبيوتر الاحترافية",
        "specs_title": "المواصفات",
        "sug_same": "مقترحات أخرى قد تعجبك",
        "sug_kb_mouse": "مقترحات طقم لوحة مفاتيح وفأرة",
        "sug_mon_hs": "مقترحات شاشات وسماعات",
        "quick_add": "+ أضف",
        "sec_monitors": "🖥️ شاشات الألعاب",
        "sec_kb_mouse": "⌨️ كيبوردات وماوسات",
        "sec_headsets": "🎧 سماعات وإكسسوارات",
        "owner_panel": "لوحة المالك",
        "manage_products": "إدارة المنتجات",
        "staff_monitor": "مراقبة الموظفين",
        "branch_cam": "مراقبة الفرع (الكاميرات)",
        "del_prod": "حذف المنتج",
        "edit_btn": "تعديل",
        "save_btn": "حفظ التعديلات",
        "cancel_btn": "إلغاء",
        "c_gold": "ذهبي فخم",
        "about": "من نحن",
        "about_sub": "متجر POWER TECH متخصص في قطع الكمبيوتر الاحترافية الجديدة والمستعملة المفحوصة مع ضمان واضح ودعم فني مستمر.",
        "explore_pages": "تصفح صفحات المتجر",
        "featured_pick": "⭐ مختارات مميزة",
        "add_prod": "إضافة منتج جديد",
        "monthly_badge": "عروض هذا الشهر",
        "monthly_note": "يختار النظام المنتجات المخفّضة تلقائياً وتتجدد كل شهر.",
    },
    "en": {
        "brand": "POWER TECH",
        "home": "Home",
        "deals": "Deals",
        "popular": "Popular",
        "new": "New",
        "used": "Used",
        "support": "Support",
        "all": "All",
        "search_ph": "Search components, GPUs, processors...",
        "login": "Sign In",
        "register": "Create Account",
        "logout": "Logout",
        "cart": "Cart",
        "welcome": "Welcome,",
        "settings": "Settings",
        "lang_label": "Language",
        "theme_label": "Theme",
        "theme_dark": "Dark",
        "theme_light": "Light",
        "settings_sub": "Customize language, appearance mode, and site accent color.",
        "lang_desc": "Choose interface language and layout direction",
        "theme_desc": "Switch between Dark Mode and Light Mode",
        "accent_label": "Accent Color",
        "accent_desc": "Pick your favorite highlight and button color",
        "c_neon": "Neon Cyan",
        "c_red": "Gaming Red",
        "c_green": "Neon Green",
        "c_orange": "Power Orange",
        "lang_other": "العربية",
        "lang_other_code": "ar",
        "sections": "Categories",
        "menu": "Menu",
        "hero_title": "UNLEASH NEXT-GEN POWER",
        "hero_sub": "Upgrade your battle station with cutting-edge GPUs, processors, high-speed memory, and certified pre-owned hardware.",
        "shop_now": "SHOP NOW",
        "explore_deals": "EXPLORE DEALS",
        "trending": "Trending Now: RTX 5090 & Ryzen 9000 Series in stock",
        "view_all": "View All",
        "sort_def": "Default Sort",
        "sort_asc": "Price: Low to High",
        "sort_desc": "Price: High to Low",
        "empty_search": "No matching products found. Try another keyword.",
        "add_cart": "Add to Cart",
        "badge_new": "NEW",
        "badge_used": "USED",
        "badge_off": "OFF",
        "sec_deals": "🔥 TODAY'S DEALS",
        "sec_pop": "⭐ FEATURING HARDWARE",
        "sec_new": "✨ NEW ARRIVALS",
        "sec_used": "♻️ CERTIFIED PRE-OWNED",
        "used_title": "Certified Pre-Owned — Tested & 30-Day Warranty",
        "search_res": "Search Results",
        "cond_label": "Condition:",
        "used_b1": "Fully stress-tested before listing",
        "used_b2": "30-day warranty on all pre-owned parts",
        "used_b3": "7-day return policy",
        "new_b1": "Brand new in original factory box",
        "new_b2": "1-year official warranty",
        "new_b3": "Fast shipping in 2–4 business days",
        "cart_title": "Shopping Cart",
        "th_prod": "Product",
        "th_price": "Price",
        "th_qty": "Qty",
        "th_total": "Subtotal",
        "remove": "Remove",
        "total": "Total:",
        "checkout": "Checkout",
        "cart_empty": "Your cart is empty. Pick a component to get started.",
        "browse": "Browse Hardware",
        "login_title": "Sign In",
        "reg_title": "Create Account",
        "name": "Full Name",
        "email": "Email Address",
        "pw": "Password",
        "login_btn": "Sign In",
        "reg_btn": "Create Account",
        "no_acc": "Don't have an account?",
        "create_acc": "Create one",
        "has_acc": "Already have an account?",
        "sign_in": "Sign In",
        "sup_title": "Technical Support & Customer Care",
        "call_us": "Call Us",
        "mail_us": "Email",
        "hours": "Working Hours",
        "hours_val": "Daily 9 AM – 9 PM",
        "faq": "Frequently Asked Questions",
        "faq1_q": "How long does shipping take?",
        "faq1_a": "2 to 4 business days depending on your city.",
        "faq2_q": "Are pre-owned parts covered by warranty?",
        "faq2_a": "Yes, every pre-owned component is tested and includes a 30-day warranty.",
        "faq3_q": "How do I return an item?",
        "faq3_a": "Within 7 days of delivery in original condition via the support form.",
        "faq4_q": "How do I check compatibility with my PC?",
        "faq4_a": "Send us your PC specs and our technical team will help you choose.",
        "sup_form": "Submit a Support Ticket",
        "issue_type": "Topic",
        "opt1": "Product Inquiry",
        "opt2": "Technical Issue",
        "opt3": "Return Request",
        "opt4": "Order Issue",
        "msg": "Message",
        "send": "Send Request",
        "footer_note": "Next-Gen PC Components Store",
        "specs_title": "Specifications",
        "sug_same": "More Recommendations",
        "sug_kb_mouse": "Suggested Keyboards & Mice",
        "sug_mon_hs": "Suggested Monitors & Headsets",
        "quick_add": "+ Add",
        "sec_monitors": "🖥️ GAMING MONITORS",
        "sec_kb_mouse": "⌨️ KEYBOARDS & MICE",
        "sec_headsets": "🎧 HEADSETS & AUDIO",
        "owner_panel": "Owner Panel",
        "manage_products": "Manage Products",
        "staff_monitor": "Staff Monitor",
        "branch_cam": "Branch Monitor (Cameras)",
        "del_prod": "Delete Product",
        "edit_btn": "Edit",
        "save_btn": "Save Changes",
        "cancel_btn": "Cancel",
        "c_gold": "Luxury Gold",
        "about": "About Us",
        "about_sub": "POWER TECH specializes in high-performance new and certified pre-owned PC hardware with clear warranties and dedicated support.",
        "explore_pages": "Explore Store Pages",
        "featured_pick": "⭐ Featured Picks",
        "add_prod": "Add New Product",
        "monthly_badge": "Monthly Deals",
        "monthly_note": "Discounts are auto-selected by the system and rotate every month.",
    },
}

COND_EN = {"ممتاز": "Excellent", "جيد جداً": "Very Good", "جيد": "Good"}
SUB_AR = {"cpu": "قوة أكبر", "gpu": "أداء احترافي", "ram": "موثوقية أكبر", "ssd": "سرعة أعلى", "mb": "أداء أقوى", "psu": "جودة عالية"}
SUB_EN = {"cpu": "High Core Power", "gpu": "Ray Tracing & AI", "ram": "Extreme Speed", "ssd": "Gen4 / Gen5 NVMe", "mb": "PCIe 5.0 & WiFi", "psu": "80+ Certified"}

# ---------------- المنتجات ----------------
# flags: n=جديد  p=الأكثر شيوعاً  u=مستعمل | old=السعر قبل الخصم | cond=حالة المستعمل
PRODUCTS = []


def P(cat, name, price, desc, flags="", old=0, cond=""):
    PRODUCTS.append(dict(id=len(PRODUCTS) + 1, cat=cat, name=name, price=price, desc=desc,
                         old=old, cond=cond, new="n" in flags, pop="p" in flags, used="u" in flags))


# المعالجات
P("cpu", "AMD Ryzen 9 9950X", 649, "16 نواة و32 خيطاً بمعمارية Zen 5، للألعاب والمونتاج والعمل الاحترافي.", "np")
P("cpu", "AMD Ryzen 7 9800X3D", 479, "أفضل معالج للألعاب بفضل ذاكرة 3D V-Cache، أداء استثنائي في الإطارات.", "np")
P("cpu", "Intel Core Ultra 9 285K", 589, "24 نواة من الجيل الجديد تجمع الأداء العالي وكفاءة الطاقة.", "n")
P("cpu", "AMD Ryzen 5 9600X", 279, "6 أنوية سريعة، خيار متوازن لتجميعة ألعاب حديثة.", "n")
P("cpu", "Intel Core Ultra 7 265K", 394, "20 نواة للمهام المتعددة والألعاب بسعر أقل من الفئة الأعلى.", "n", 429)
P("cpu", "AMD Ryzen 5 7600", 199, "معالج اقتصادي بـ 6 أنوية ومنصة AM5 طويلة العمر.", "p", 229)
P("cpu", "Intel Core i5-14400F", 169, "10 أنوية بسعر مناسب، يحتاج كرت شاشة منفصلاً.", "p", 199)
P("cpu", "Intel Core i7-14700K", 359, "20 نواة وقابل لرفع السرعة، قوي للألعاب والبث.", "", 409)
# كروت الشاشة
P("gpu", "NVIDIA GeForce RTX 5090 32GB", 1999, "أقوى كرت شاشة بذاكرة 32GB GDDR7 لألعاب 4K وأعمال الذكاء الاصطناعي.", "n")
P("gpu", "NVIDIA GeForce RTX 5080 16GB", 999, "ذاكرة GDDR7 ودعم DLSS 4 لألعاب 4K بسلاسة.", "np")
P("gpu", "NVIDIA GeForce RTX 5070 Ti 16GB", 749, "أداء عالٍ لألعاب 1440p و4K مع تتبع الأشعة.", "n")
P("gpu", "NVIDIA GeForce RTX 5070 12GB", 549, "كرت ممتاز لألعاب 1440p بكفاءة طاقة جيدة.", "np")
P("gpu", "AMD Radeon RX 9070 XT 16GB", 599, "منافس قوي بسعر مناسب، يدعم FSR 4 وتتبع الأشعة.", "np")
P("gpu", "AMD Radeon RX 9060 XT 16GB", 349, "ذاكرة 16GB بسعر متوسط، ممتاز لألعاب 1080p و1440p.", "n")
P("gpu", "NVIDIA GeForce RTX 4060 8GB", 299, "كرت اقتصادي لألعاب 1080p، هادئ وقليل الاستهلاك.", "p", 329)
P("gpu", "NVIDIA GeForce RTX 4070 Super 12GB", 599, "أداء قوي لألعاب 1440p مع دعم DLSS 3.", "", 649)
# الذاكرة
P("ram", "Corsair Vengeance DDR5 32GB 6000MHz", 119, "طقم 2×16GB بسرعة 6000MHz، مثالي للمعالجات الحديثة.", "np")
P("ram", "G.Skill Trident Z5 RGB 64GB DDR5 6400", 229, "سعة 64GB مع إضاءة RGB وتبريد معدني للأعمال الثقيلة.", "n")
P("ram", "TeamGroup T-Force Delta RGB 32GB DDR5", 129, "ذاكرة 6400MHz بإضاءة ساحرة على كامل الواجهة.", "n")
P("ram", "Kingston Fury Beast DDR5 16GB 5600", 62, "ذاكرة DDR5 اقتصادية وموثوقة لبناء جهاز جديد.", "p")
P("ram", "Corsair Vengeance LPX DDR4 16GB 3200", 42, "الأشهر لترقية الأجهزة القديمة بتوافق واسع.", "p", 52)
P("ram", "Crucial Pro DDR5 32GB 5600", 94, "طقم 2×16GB بجودة عالية وتصميم بسيط.", "", 109)
P("ram", "Kingston Fury DDR4 32GB 3600", 78, "سعة 32GB لأجهزة DDR4 بسرعة عالية.", "")
# أقراص SSD
P("ssd", "Samsung 990 PRO 2TB NVMe", 179, "PCIe 4.0 بسرعة قراءة 7450MB/s، سريع وعمره طويل.", "np")
P("ssd", "Crucial T705 2TB Gen5", 349, "أسرع الأقراص بتقنية PCIe 5.0 وسرعة تتجاوز 14000MB/s.", "n")
P("ssd", "Seagate FireCuda 530 2TB", 199, "قرص مخصص للألعاب ومتانة عالية في الكتابة.", "n")
P("ssd", "WD Black SN850X 1TB", 89, "يقلل أوقات تحميل الألعاب بشكل ملحوظ.", "p", 109)
P("ssd", "Samsung 870 EVO 1TB SATA", 79, "قرص SATA موثوق لتسريع الأجهزة القديمة واللابتوبات.", "p")
P("ssd", "Crucial P3 Plus 1TB NVMe", 58, "سعة 1TB بسعر اقتصادي وسرعة جيدة.", "", 72)
P("ssd", "Kingston NV3 500GB NVMe", 36, "أرخص طريقة للحصول على قرص NVMe سريع.", "")
# اللوحات الأم
P("mb", "ASUS ROG STRIX X870E-E WiFi", 499, "لوحة AM5 للمحترفين مع WiFi 7 وPCIe 5.0 ومبرّدات ضخمة.", "n")
P("mb", "MSI PRO B850-P WIFI", 169, "لوحة AM5 حديثة بسعر مناسب مع WiFi مدمج.", "n")
P("mb", "ASUS PRIME Z890-P", 259, "لوحة لمعالجات Intel Core Ultra مع ذاكرة DDR5.", "n")
P("mb", "MSI MAG B650 TOMAHAWK WIFI", 219, "الأكثر مبيعاً لمعالجات AMD بتبريد قوي وتوصيلات كثيرة.", "p")
P("mb", "Gigabyte B760M DS3H DDR4", 104, "لوحة صغيرة بذاكرة DDR4 لتجميعة اقتصادية.", "", 119)
# مزوّدات الطاقة
P("psu", "Corsair RM850x 850W 80+ Gold", 149, "كفاءة ذهبية وكابلات معيارية وهدوء تام، ضمان 10 سنوات.", "p")
P("psu", "Seasonic Focus GX-1000 1000W", 189, "طاقة 1000W لكروت الشاشة القوية مع دعم ATX 3.1.", "n")
P("psu", "MSI MAG A750GL 750W PCIe5", 99, "يدعم كروت الجيل الجديد مع كابل 12V-2x6.", "", 119)
P("psu", "Cooler Master MWE 650W Bronze", 64, "مزوّد اقتصادي لأجهزة الألعاب المتوسطة.", "p")
# المستعمل
P("cpu", "Intel Core i7-12700K (مستعمل)", 169, "استخدام سنة واحدة، بدون خدوش، حرارته طبيعية ويعمل بكفاءة كاملة. بدون مبرّد.", "u", cond="ممتاز")
P("cpu", "AMD Ryzen 5 5600X (مستعمل)", 89, "استخدام سنتين في الألعاب، تم تغيير المعجون الحراري، مع المبرّد الأصلي.", "u", cond="جيد جداً")
P("cpu", "AMD Ryzen 7 5700X (مستعمل)", 109, "استخدام 8 أشهر فقط، نظيف جداً ومع علبته الأصلية.", "u", cond="ممتاز")
P("gpu", "NVIDIA GeForce RTX 3070 8GB (مستعمل)", 229, "استخدام سنتين، المراوح نظيفة وتعمل بصمت، مع الكرتونة الأصلية. لم يُستخدم في التعدين.", "u", cond="جيد جداً")
P("gpu", "NVIDIA GeForce RTX 3060 Ti 8GB (مستعمل)", 179, "يعمل بشكل ممتاز، فيه خدوش بسيطة على الغلاف الخارجي فقط.", "u", cond="جيد")
P("gpu", "AMD Radeon RX 6700 XT 12GB (مستعمل)", 169, "استخدام سنة ونصف، الحرارة ممتازة ولا توجد أي مشاكل.", "u", cond="ممتاز")
P("gpu", "NVIDIA GeForce GTX 1660 Super (مستعمل)", 89, "مناسب للألعاب الخفيفة، تم تنظيفه وتغيير المعجون الحراري.", "u", cond="جيد")
P("ram", "Corsair Vengeance DDR4 32GB 3200 (مستعمل)", 55, "طقم 2×16GB سليم وتم فحصه باختبار MemTest دون أي أخطاء.", "u", cond="ممتاز")
P("ram", "G.Skill Ripjaws DDR4 16GB 3600 (مستعمل)", 28, "استخدام سنتين، يعمل بكامل سرعته، فيه علامات استخدام بسيطة.", "u", cond="جيد جداً")
P("ssd", "Samsung 970 EVO Plus 1TB (مستعمل)", 59, "صحة القرص 92% بحسب الفحص، سرعات كاملة.", "u", cond="جيد جداً")
P("ssd", "WD Blue SN570 500GB (مستعمل)", 24, "صحة القرص 95%، استخدام خفيف في جهاز مكتبي.", "u", cond="ممتاز")
P("ssd", "Samsung 860 EVO 500GB SATA (مستعمل)", 28, "صحة القرص 88%، مناسب كقرص ثانوي للتخزين.", "u", cond="جيد")
P("mb", "ASUS TUF B550-PLUS (مستعمل)", 89, "تعمل بكل المنافذ والفتحات، فُحصت مع معالج وذاكرة قبل البيع.", "u", cond="جيد جداً")
P("psu", "Corsair CX650M 650W (مستعمل)", 39, "استخدام 3 سنوات، يعمل بثبات تام ومعه كل الكابلات.", "u", cond="جيد")

# ---------------- منتجات إضافية ----------------
# الأسعار بالدولار وهي أسعار تجريبية قابلة للتعديل وليست أسعاراً لحظية.
# المعالجات
P("cpu", "AMD Ryzen 9 9900X", 429, "12 نواة و24 خيطاً بمعمارية Zen 5، مناسب للألعاب وصناعة المحتوى.", "np")
P("cpu", "AMD Ryzen 7 9700X", 329, "8 أنوية بكفاءة طاقة ممتازة وأداء قوي للألعاب والمهام اليومية.", "n")
P("cpu", "AMD Ryzen 5 7500F", 159, "6 أنوية على منصة AM5، خيار اقتصادي لتجميعة ألعاب حديثة.", "p")
P("cpu", "Intel Core i9-14900K", 519, "معالج رائد بترددات عالية للأعمال الثقيلة والألعاب.", "p")
P("cpu", "Intel Core i7-14700F", 329, "20 نواة هجينة للألعاب والبث وتعدد المهام.", "n")
P("cpu", "Intel Core i5-14600K", 249, "14 نواة مع قابلية رفع التردد، مناسب للألعاب والإنتاجية.", "n")
P("cpu", "Intel Core i5-12400F", 119, "معالج اقتصادي بست أنوية لتجميعات الألعاب الأساسية.", "p")
P("cpu", "AMD Ryzen 5 5600", 99, "ست أنوية لمنصة AM4، ترقية مناسبة للأجهزة الاقتصادية.", "p")
# كروت الشاشة
P("gpu", "NVIDIA GeForce RTX 5070 Ti 16GB ASUS TUF", 829, "نسخة بتبريد ثلاثي المراوح وهيكل متين وذاكرة 16GB.", "n")
P("gpu", "NVIDIA GeForce RTX 5060 Ti 16GB", 429, "ذاكرة كبيرة لألعاب 1080p و1440p وصناعة المحتوى.", "n")
P("gpu", "NVIDIA GeForce RTX 5060 8GB", 299, "خيار حديث للألعاب بدقة 1080p مع تقنيات DLSS.", "np")
P("gpu", "AMD Radeon RX 7900 XTX 24GB", 899, "ذاكرة 24GB وأداء قوي للألعاب بدقة 4K.", "p")
P("gpu", "AMD Radeon RX 7800 XT 16GB", 479, "كرت مناسب لألعاب 1440p مع ذاكرة 16GB.", "p")
P("gpu", "AMD Radeon RX 7700 XT 12GB", 399, "أداء متوازن للألعاب بدقة 1440p.", "n")
P("gpu", "Intel Arc B580 12GB", 249, "كرت اقتصادي بذاكرة 12GB للألعاب الحديثة.", "n")
P("gpu", "NVIDIA GeForce RTX 3060 12GB", 259, "ذاكرة 12GB مناسبة للألعاب والاستخدام الإبداعي.", "p")
# الذاكرة RAM
P("ram", "Corsair Vengeance DDR5 64GB 6000MHz", 199, "طقم 2×32GB بسرعة 6000MHz للألعاب والعمل الاحترافي.", "n")
P("ram", "Kingston Fury Beast DDR5 32GB 6000MHz", 109, "طقم DDR5 بسعة 32GB وتوافق واسع مع المنصات الحديثة.", "np")
P("ram", "G.Skill Flare X5 DDR5 32GB 6000MHz", 114, "ذاكرة منخفضة الارتفاع مناسبة لمنصات AMD AM5.", "n")
P("ram", "TeamGroup T-Create Expert 64GB DDR5", 184, "سعة 64GB للبرامج الثقيلة وتعدد المهام.", "n")
P("ram", "Patriot Viper Steel DDR4 32GB 3600MHz", 69, "طقم DDR4 سريع لترقية أجهزة AM4 وIntel المتوافقة.", "p")
P("ram", "Crucial DDR4 8GB 3200MHz", 22, "وحدة ذاكرة 8GB للاستخدام المكتبي والترقية الاقتصادية.", "")
# أقراص SSD
P("ssd", "Samsung 990 EVO Plus 1TB NVMe", 99, "قرص M.2 سريع بسعة 1TB لنظام التشغيل والألعاب.", "np")
P("ssd", "WD Black SN770 2TB NVMe", 139, "سعة 2TB للألعاب والمكتبات الكبيرة مع واجهة PCIe 4.0.", "n")
P("ssd", "Kingston KC3000 2TB NVMe", 159, "قرص PCIe 4.0 عالي الأداء للأعمال ونقل الملفات.", "p")
P("ssd", "Crucial P3 Plus 2TB NVMe", 109, "سعة كبيرة بسعر اقتصادي للتخزين والألعاب.", "n")
P("ssd", "WD Blue SN580 1TB NVMe", 74, "قرص موفر للطاقة مناسب للحواسيب المكتبية والمحمولة.", "p")
P("ssd", "SanDisk Ultra 3D 1TB SATA", 84, "قرص SATA لترقية سرعة الأجهزة التي لا تدعم NVMe.", "")
P("ssd", "Lexar NM790 2TB NVMe", 149, "قرص PCIe 4.0 سريع بسعة 2TB وتصميم M.2.", "n")
# اللوحات الأم
P("mb", "MSI MAG X870 TOMAHAWK WIFI", 289, "لوحة AM5 مع WiFi 7 ودعم DDR5 وPCIe 5.0.", "n")
P("mb", "Gigabyte X870 AORUS ELITE WIFI7", 279, "لوحة AM5 بتوصيلات حديثة وتبريد قوي لمكونات الطاقة.", "n")
P("mb", "ASUS TUF GAMING B650-PLUS WIFI", 189, "لوحة AM5 متينة مع WiFi مدمج ودعم DDR5.", "p")
P("mb", "ASRock B650M Pro RS", 129, "لوحة mATX اقتصادية لمعالجات Ryzen 7000 و8000 و9000 بعد تحديث BIOS المناسب.", "n")
P("mb", "MSI PRO B760M-A WIFI DDR5", 149, "لوحة Intel LGA1700 صغيرة مع WiFi ودعم DDR5.", "")
P("mb", "Gigabyte Z790 AORUS ELITE AX", 239, "لوحة LGA1700 للفئة العليا مع WiFi وتبريد موسع.", "p")
# مزودات الطاقة
P("psu", "Corsair RM1000e 1000W 80+ Gold", 169, "مزود طاقة معياري بالكامل بقدرة 1000W وكفاءة Gold.", "n")
P("psu", "be quiet! Pure Power 12 M 850W", 139, "مزود هادئ بمعيار ATX 3.0 وكفاءة 80+ Gold.", "p")
P("psu", "Thermaltake Toughpower GF A3 750W", 94, "قدرة 750W مع دعم ATX 3.0 وكابل PCIe 5.0.", "n")
P("psu", "Cooler Master MWE Gold 850 V2", 109, "كفاءة Gold وقدرة مناسبة لتجميعات الألعاب المتوسطة والعالية.", "p")
P("psu", "MSI MAG A650BN 650W Bronze", 59, "مزود طاقة اقتصادي بقدرة 650W لتجميعات الفئة المتوسطة.", "")
# تبريد وملحقات إضافية — ضمن قسم مزودات الطاقة مؤقتاً لأن أقسام الموقع الحالية ستة فقط.
P("psu", "DeepCool AK620 CPU Cooler", 59, "مبرد هوائي مزدوج البرج ومروحتي 120mm لتبريد المعالجات المتوافقة.", "n")
P("psu", "Arctic Liquid Freezer III 360", 119, "مبرد مائي AIO بمقاس 360mm للأجهزة عالية الأداء.", "n")
P("psu", "Lian Li UNI FAN SL-INF 120 3-Pack", 89, "ثلاث مراوح بصوت منخفض وإضاءة ARGB قابلة للتحكم.", "p")

BY_ID = {p["id"]: p for p in PRODUCTS}

# ---------------- منتجات إضافية ضخمة (قطع + إكسسوارات للرئيسية فقط) ----------------
# معالجات إضافية
P("cpu", "AMD Ryzen 9 7950X3D", 599, "16 نواة و32 خيطاً مع ذاكرة 3D V-Cache للألعاب والإنتاجية.", "p", 679)
P("cpu", "AMD Ryzen 9 7900X", 389, "12 نواة بمعمارية Zen 4 وتردد يصل إلى 5.6GHz.", "", 449)
P("cpu", "AMD Ryzen 7 7800X3D", 399, "معالج الألعاب الشهير بكفاءة طاقة عالية وإطارات ممتازة.", "p", 449)
P("cpu", "AMD Ryzen 7 7700X", 299, "8 أنوية لمنصة AM5، ممتاز للألعاب وصناعة المحتوى.", "")
P("cpu", "Intel Core Ultra 5 245K", 289, "14 نواة من الجيل الجديد بأداء متوازن وسعر منافس.", "n")
P("cpu", "Intel Core i9-13900K", 439, "24 نواة قوية للمونتاج والرندر والألعاب الثقيلة.", "", 499)
P("cpu", "Intel Core i7-13700K", 319, "16 نواة مع قابلية رفع التردد على منصة LGA1700.", "")
P("cpu", "Intel Core i5-13600K", 229, "14 نواة متوازنة للألعاب والبث اليومي.", "p")
# كروت شاشة إضافية
P("gpu", "NVIDIA GeForce RTX 4090 24GB", 1699, "أداء فائق بدقة 4K وذاكرة 24GB GDDR6X للعمل الاحترافي والألعاب.", "p", 1849)
P("gpu", "NVIDIA GeForce RTX 4080 Super 16GB", 999, "تبريد قوي ودعم DLSS 3 لألعاب 4K بسلاسة.", "", 1099)
P("gpu", "NVIDIA GeForce RTX 4070 Ti Super 16GB", 799, "ذاكرة 16GB لألعاب 1440p و4K مع تتبع الأشعة.", "p")
P("gpu", "AMD Radeon RX 7900 XT 20GB", 699, "ذاكرة 20GB وأداء عالٍ في الدقات المرتفعة.", "", 769)
P("gpu", "AMD Radeon RX 7600 XT 16GB", 319, "ذاكرة كبيرة بسعر اقتصادي لألعاب 1080p و1440p.", "n")
P("gpu", "Intel Arc B570 10GB", 219, "كرت اقتصادي حديث بذاكرة 10GB لتجميعات الميزانية.", "n")
# ذواكر إضافية
P("ram", "G.Skill Trident Z5 Neo RGB 32GB DDR5 6000", 124, "مصممة لمعالجات AMD EXPO بتوقيتات سريعة وإضاءة RGB.", "n")
P("ram", "Corsair Dominator Titanium 64GB DDR5 6600", 289, "أعلى فئة من Corsair بتبريد معدني وإضاءة قابلة للتخصيص.", "n")
P("ram", "Kingston Fury Renegade 32GB DDR5 6400", 139, "أداء عالٍ لمحترفي كسر السرعة والألعاب.", "")
P("ram", "TeamGroup T-Force Vulcan DDR5 32GB 5600", 88, "خيار اقتصادي منخفض الارتفاع بأداء مستقر.", "p")
P("ram", "Corsair Vengeance RGB Pro 32GB DDR4 3600", 84, "إضاءة RGB وتبريد فعال لأجهزة DDR4.", "", 99)
# أقراص SSD إضافية
P("ssd", "Samsung 990 PRO 4TB NVMe", 319, "سعة ضخمة 4TB وسرعة قراءة تصل إلى 7450MB/s.", "np")
P("ssd", "WD Black SN850X 2TB NVMe", 159, "قرص ألعاب فائق السرعة مع وضع Game Mode.", "p", 189)
P("ssd", "Kingston Fury Renegade 2TB NVMe", 169, "سرعة قراءة 7300MB/s ومناسب للبلايستيشن والكمبيوتر.", "n")
P("ssd", "Crucial T500 2TB NVMe", 144, "قرص PCIe 4.0 بكفاءة طاقة عالية وسرعات ممتازة.", "")
P("ssd", "TeamGroup MP44L 1TB NVMe", 56, "خيار اقتصادي ممتاز لبناء تجميعة ألعاب حديثة.", "p")
# لوحات أم ومزودات طاقة إضافية
P("mb", "ASUS ROG MAXIMUS Z890 HERO", 599, "لوحة رئيسية للفئة العليا بمنافذ Thunderbolt ودعم WiFi 7.", "n")
P("mb", "Gigabyte B650 AORUS ELITE AX", 199, "خيار متوازن لمنصة AM5 مع WiFi 6E وتبريد قوي.", "p", 229)
P("mb", "MSI MAG B760 TOMAHAWK WIFI", 189, "لوحة Intel LGA1700 متينة مع دعم DDR5.", "")
P("psu", "ASUS ROG Thor 1000W Platinum II", 299, "شاشة OLED لمراقبة الاستهلاك وكفاءة Platinum.", "n")
P("psu", "Corsair RM750e 750W 80+ Gold", 99, "معياري بالكامل ويدعم ATX 3.0 بصوت هادئ.", "p", 119)
P("psu", "Seasonic Vertex GX-1200 1200W", 249, "طاقة هائلة لتجميعات كروت الفئة العليا.", "n")

# شاشات الألعاب (تظهر فقط في القائمة الرئيسية والمقترحات)
P("monitor", "Samsung Odyssey G6 OLED 27″ 360Hz", 799, "شاشة OLED بدقة 1440p ومعدل تحديث 360Hz وزمن استجابة 0.03ms.", "np", 899)
P("monitor", "LG UltraGear 27GP850 27″ 180Hz IPS", 349, "لوحة Nano IPS بدقة 2K وألوان دقيقة وزمن استجابة 1ms.", "p", 399)
P("monitor", "ASUS ROG Strix XG27ACS 27″ 180Hz", 299, "شاشة Fast IPS مع USB-C ودعم G-Sync Compatible.", "n")
P("monitor", "MSI MAG 274QRF QD E2 27″ 180Hz", 279, "تقنية Quantum Dot لألوان زاهية بدقة 1440p.", "n")
P("monitor", "Dell Alienware AW3423DWF 34″ OLED", 799, "شاشة عريضة منحنية QD-OLED بتجربة غامرة للألعاب والعمل.", "p", 949)
P("monitor", "AOC 24G4 24″ 180Hz IPS", 149, "شاشة ألعاب اقتصادية ممتازة بدقة FHD ومعدل 180Hz.", "p")
P("monitor", "Gigabyte M32U 32″ 4K 144Hz", 599, "شاشة 4K كبيرة مع مفتاح KVM مدمج لتبديل الأجهزة.", "", 679)
P("monitor", "BenQ ZOWIE XL2546X 24.5″ 240Hz", 449, "شاشة احترافية للرياضات الإلكترونية بتقنية DyAc 2.", "n")

# كيبوردات الألعاب (تظهر فقط في القائمة الرئيسية والمقترحات)
P("keyboard", "Logitech G Pro X TKL Rapid", 169, "مفاتيح مغناطيسية قابلة للتعديل واستجابة فائقة للبطولات.", "n")
P("keyboard", "Razer BlackWidow V4 Pro Mechanical", 199, "كيبورد ميكانيكي كامل مع مسند معصم مريح وإضاءة RGB.", "p", 229)
P("keyboard", "Corsair K70 RGB TKL Champion", 129, "هيكل ألمنيوم متين ومفاتيح سريعة للألعاب التنافسية.", "p")
P("keyboard", "Keychron Q1 Pro Wireless QMK", 199, "هيكل CNC ألمنيوم بالكامل مع اتصال لاسلكي وتخصيص مفتوح.", "n")
P("keyboard", "ASUS ROG Azoth 75% Wireless", 229, "شاشة OLED مدمجة ومفاتيح قابلة للتبديل الساخن.", "n", 249)
P("keyboard", "HyperX Alloy Origins Core TKL", 89, "تصميم مدمج ومفاتيح ميكانيكية ناعمة بسعر ممتاز.", "p")
P("keyboard", "SteelSeries Apex Pro TKL Wireless", 219, "مفاتيح OmniPoint 2.0 واتصال لاسلكي منخفض التأخير.", "")
P("keyboard", "Redragon K552 Kumara RGB", 39, "كيبورد اقتصادي متين للمبتدئين في ألعاب الكمبيوتر.", "p")

# ماوسات الألعاب (تظهر فقط في القائمة الرئيسية والمقترحات)
P("mouse", "Logitech G Pro X Superlight 2", 149, "وزن خفيف جداً 60 غرام ومستشعر HERO 2 بدقة 32000 DPI.", "np", 169)
P("mouse", "Razer DeathAdder V3 Pro Wireless", 139, "تصميم مريح لليد ووزن 63 غرام مع استجابة فائقة.", "p")
P("mouse", "Razer Viper V3 Pro 8K", 159, "معدل استقصاء 8000Hz ودقة تنافسية للرياضات الإلكترونية.", "n")
P("mouse", "Logitech MX Master 3S Wireless", 99, "الأفضل للعمل والإنتاجية مع عجلة تمرير مغناطيسية صامتة.", "p", 119)
P("mouse", "SteelSeries Aerox 3 Wireless", 79, "تصميم مثقّب فائق الخفة ومقاوم لرذاذ الماء.", "")
P("mouse", "Pulsar X2V2 Wireless", 99, "هيكل متناظر خفيف ومستشعر PAW3395 الاحترافي.", "n")
P("mouse", "Corsair Dark Core RGB Pro SE", 79, "دعم الشحن اللاسلكي Qi مع 8 أزرار قابلة للبرمجة.", "")
P("mouse", "HyperX Pulsefire Haste 2", 49, "ماوس خفيف بسعر اقتصادي وأداء قوي للألعاب.", "p")

# سماعات الألعاب (تظهر فقط في القائمة الرئيسية والمقترحات)
P("headset", "HyperX Cloud III Wireless", 149, "بطارية حتى 120 ساعة وصوت محيطي مريح لجلسات طويلة.", "np", 169)
P("headset", "SteelSeries Arctis Nova Pro Wireless", 319, "إلغاء ضوضاء نشط مع بطاريتين قابلتين للتبديل.", "n")
P("headset", "Logitech G Pro X 2 Lightspeed", 219, "محركات Graphene لصوت نقي وتفاصيل دقيقة في الألعاب.", "p")
P("headset", "Razer BlackShark V2 Pro 2023", 179, "ميكروفون احترافي وعزل صوت ممتاز للألعاب التنافسية.", "p", 199)
P("headset", "Corsair HS80 MAX Wireless", 159, "دعم Bluetooth و2.4GHz مع صوت Dolby Atmos.", "n")
P("headset", "Sennheiser Momentum 4 Wireless", 279, "جودة صوت استثنائية وعزل ضوضاء للموسيقى والعمل.", "", 329)

BASE_PRODUCTS = list(PRODUCTS)


def current_month_key():
    now = datetime.now()
    return f"{now.year}-{now.month:02d}"


def sync_products():
    global PRODUCTS, BY_ID
    merged = []
    for p in BASE_PRODUCTS:
        if p["id"] not in DELETED_IDS:
            item = dict(p)
            ov = EDITED_PRODUCTS.get(str(p["id"]))
            if ov:
                item.update(ov)
            merged.append(item)
    for cp in CUSTOM_PRODUCTS:
        if cp["id"] not in DELETED_IDS:
            item = dict(cp)
            ov = EDITED_PRODUCTS.get(str(cp["id"]))
            if ov:
                item.update(ov)
            merged.append(item)

    # Monthly deals: the selling price is really reduced; base_price keeps the original
    for p in merged:
        p["base_price"], p["base_old"] = p["price"], p.get("old", 0)
        p["monthly_deal"] = False
    rng = random.Random(f"powertech-deals-{current_month_key()}")
    eligible = [p for p in merged if not p["used"] and p["cat"] in CATEGORIES]
    for p in rng.sample(eligible, min(12, len(eligible))):
        pct = rng.choice([10, 12, 15, 18, 20, 25])
        if not p.get("old") or p["old"] <= p["price"]:
            p["old"] = p["price"]
            p["price"] = int(round(p["price"] * (100 - pct) / 100))
            p["monthly_deal"] = True

    PRODUCTS = merged
    BY_ID = {p["id"]: p for p in PRODUCTS}


sync_products()


# ---------------- الصور المحلية والرسومات الاحتياطية ----------------
IMAGE_DIR = os.path.join(DIR, "static", "images")
os.makedirs(IMAGE_DIR, exist_ok=True)

COMPONENT_PHOTOS = {
    "cpu": ("Cpu.jpg", "cpu.jpg"),
    "gpu": ("A Complex Graphics Card.jpg", "gpu.jpg"),
    "ram": ("RAM Module (SDRAM-DDR4).jpg", "ram.jpg"),
    "ssd": ("SSD (52997087451).jpg", "ssd.jpg"),
    "mb": ("Computer Motherboard Closeup.jpg", "motherboard.jpg"),
    "psu": ("Computer power supply units 5399.jpg", "psu.jpg"),
    "monitor": ("", "monitor.jpg"),
    "keyboard": ("", "keyboard.jpg"),
    "mouse": ("", "mouse.jpg"),
    "headset": ("", "headset.jpg"),
}

ACC_NAMES = {
    "monitor": ("شاشات", "Monitors"),
    "keyboard": ("لوحات مفاتيح", "Keyboards"),
    "mouse": ("فأرة ألعاب", "Gaming Mice"),
    "headset": ("سماعات", "Headsets"),
}


def _brand_accent(name):
    up = name.upper()
    if "NVIDIA" in up or "RTX" in up or "GTX" in up:
        return "#76b900", "NVIDIA"
    if "AMD" in up or "RYZEN" in up or "RADEON" in up:
        return "#ed1c24", "AMD"
    if "INTEL" in up:
        return "#0071c5", "INTEL"
    if "CORSAIR" in up:
        return "#f5b800", "CORSAIR"
    if "SAMSUNG" in up:
        return "#1428a0", "SAMSUNG"
    if "ASUS" in up or "ROG" in up or "TUF" in up:
        return "#d92b3a", "ASUS"
    if "MSI" in up:
        return "#e11d48", "MSI"
    return "#22d3ee", "POWER TECH"


def component_svg(p):
    accent, brand = _brand_accent(p["name"])
    short_name = p["name"].replace("(مستعمل)", "").strip()
    if len(short_name) > 26:
        short_name = short_name[:24] + ".."
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" width="400" height="300">
  <rect width="400" height="300" fill="#0f1523"/>
  <rect x="40" y="40" width="320" height="200" rx="16" fill="#171f34" stroke="{accent}" stroke-width="2"/>
  <text x="200" y="135" text-anchor="middle" font-family="Tahoma,Arial,sans-serif" font-size="22" font-weight="bold" fill="#f8fafc">{html.escape(brand)}</text>
  <text x="200" y="170" text-anchor="middle" font-family="Tahoma,Arial,sans-serif" font-size="13" fill="#94a3b8">{html.escape(short_name)}</text>
</svg>"""


@app.route("/img/<int:pid>.svg")
def img(pid):
    if pid not in BY_ID:
        abort(404)
    return Response(component_svg(BY_ID[pid]), mimetype="image/svg+xml")


app.jinja_loader = FileSystemLoader(os.path.join(DIR, "templates"))


def get_lang():
    return session.get("lang", "ar")


def cat_name(k):
    idx = 0 if get_lang() == "ar" else 1
    if k in CATEGORIES:
        return CATEGORIES[k][idx]
    if k in ACC_NAMES:
        return ACC_NAMES[k][idx]
    return k


def p_name(p):
    if get_lang() == "en":
        return p["name"].replace("(مستعمل)", "(Used)")
    return p["name"]


def p_cond(p):
    if get_lang() == "en":
        return COND_EN.get(p["cond"], p["cond"])
    return p["cond"]


def p_desc(p):
    if get_lang() == "en":
        return f"{cat_name(p['cat'])} · {SUB_EN.get(p['cat'], '')}"
    return p["desc"]


def cart_items():
    items = [{"p": BY_ID[int(i)], "qty": q, "total": BY_ID[int(i)]["price"] * q}
             for i, q in session.get("cart", {}).items() if int(i) in BY_ID]
    return items, sum(i["total"] for i in items)


def srt(items):
    s = request.args.get("sort")
    return sorted(items, key=lambda p: p["price"], reverse=(s == "desc")) if s in ("asc", "desc") else items


def pimg(p):
    for ext in ("jpg", "jpeg", "png", "webp", "svg", "JPG", "PNG"):
        fname = f"{p['id']}.{ext}"
        if os.path.exists(os.path.join(IMAGE_DIR, fname)):
            return url_for("static", filename=f"images/{fname}", v=5)
    if p["cat"] in COMPONENT_PHOTOS:
        local_name = COMPONENT_PHOTOS[p["cat"]][1]
        if os.path.exists(os.path.join(IMAGE_DIR, local_name)):
            return url_for("static", filename=f"images/{local_name}", v=5)
    return url_for("img", pid=p["id"], v=5)


@app.route("/lang/<code>")
def set_lang(code):
    if code in ("ar", "en"):
        session["lang"] = code
    return redirect(request.referrer or url_for("home"))


@app.context_processor
def inject():
    lang = get_lang()
    return {
        "lang": lang,
        "t": T[lang],
        "SUB": SUB_AR if lang == "ar" else SUB_EN,
        "cat_name": cat_name,
        "p_name": p_name,
        "p_cond": p_cond,
        "p_desc": p_desc,
        "pimg": pimg,
        "cats": CATEGORIES,
        "user": session.get("user"),
        "is_owner": is_owner(),
        "month_key": current_month_key(),
        "cart_count": sum(session.get("cart", {}).values()),
    }


def page(title, items, active, link=None):
    return render_template("list.html", sections=[(title, srt(items), link)], title=title, active=active)


def _guess_brand(name):
    up = name.upper()
    for key, label in [
        ("NVIDIA", "NVIDIA"), ("AMD", "AMD"), ("INTEL", "Intel"),
        ("SAMSUNG", "Samsung"), ("CORSAIR", "Corsair"), ("G.SKILL", "G.Skill"),
        ("KINGSTON", "Kingston"), ("CRUCIAL", "Crucial"), ("TEAMGROUP", "TeamGroup"),
        ("SEAGATE", "Seagate"), ("WD ", "Western Digital"), ("SANDISK", "SanDisk"),
        ("LEXAR", "Lexar"), ("ASUS", "ASUS"), ("MSI", "MSI"), ("GIGABYTE", "Gigabyte"),
        ("ASROCK", "ASRock"), ("SEASONIC", "Seasonic"), ("BE QUIET", "be quiet!"),
        ("THERMALTAKE", "Thermaltake"), ("COOLER MASTER", "Cooler Master"),
        ("DEEPCOOL", "DeepCool"), ("ARCTIC", "Arctic"), ("LIAN LI", "Lian Li"),
        ("LOGITECH", "Logitech"), ("RAZER", "Razer"), ("HYPERX", "HyperX"),
        ("STEELSERIES", "SteelSeries"), ("KEYCHRON", "Keychron"), ("REDRAGON", "Redragon"),
        ("PULSAR", "Pulsar"), ("DELL", "Dell"), ("LG ", "LG"), ("AOC", "AOC"),
        ("BENQ", "BenQ"), ("SENNHEISER", "Sennheiser"), ("PATRIOT", "Patriot"),
    ]:
        if key in up:
            return label
    return "POWER TECH"


def get_specs(p, lang="ar"):
    import re
    name = p["name"]
    desc = p["desc"]
    cat = p["cat"]
    brand = _guess_brand(name)
    sku = f"PT-{100000 + p['id'] * 17}"
    model = name.replace("(مستعمل)", "").strip()
    cond_txt = (COND_EN.get(p["cond"], "Used") if lang == "en" else p["cond"]) if p["used"] else ("New - Original Box" if lang == "en" else "جديد بالكرتونة الأصلية")
    war_txt = ("30 Days" if lang == "en" else "30 يوماً") if p["used"] else ("1 Year Official Warranty" if lang == "en" else "سنة كاملة من الوكيل")

    if lang == "ar":
        rows = [
            ("رقم الصنف", sku),
            ("العلامة التجارية", brand),
            ("الموديل", model),
            ("الفئة", cat_name(cat)),
            ("الحالة", cond_txt),
            ("الضمان", war_txt),
        ]
    else:
        rows = [
            ("Item Number", sku),
            ("Brand", brand),
            ("Model", model),
            ("Category", cat_name(cat)),
            ("Condition", cond_txt),
            ("Warranty", war_txt),
        ]

    # Category-specific technical rows
    m_gb = re.search(r"(\d+\s?(?:GB|TB))", name, re.I)
    m_hz = re.search(r"(\d+\s?(?:Hz|MHz))", name + " " + desc, re.I)
    m_in = re.search(r'(\d+(?:\.\d+)?[″"])', name)
    m_w = re.search(r"(\d+W)", name, re.I)

    if cat == "cpu":
        m_c = re.search(r"(\d+)\s?نواة", desc)
        platform = "AM5 / AM4 (AMD)" if "AMD" in brand.upper() or "RYZEN" in name.upper() else "LGA1700 / LGA1851 (Intel)"
        if lang == "ar":
            if m_c: rows.append(("عدد الأنوية", f"{m_c.group(1)} نواة"))
            rows.append(("المنصة / المقبس", platform))
            rows.append(("نوع الاستخدام", "الألعاب والمونتاج والعمل الاحترافي"))
        else:
            if m_c: rows.append(("Core Count", f"{m_c.group(1)} Cores"))
            rows.append(("Platform / Socket", platform))
            rows.append(("Recommended Use", "Gaming, Editing & Productivity"))
    elif cat == "gpu":
        if lang == "ar":
            if m_gb: rows.append(("سعة ذاكرة الفيديو VRAM", m_gb.group(1).upper()))
            rows.append(("واجهة التوصيل", "PCI Express 4.0 / 5.0 x16"))
            rows.append(("المزايا", "دعم تتبع الأشعة Ray Tracing و DLSS / FSR"))
        else:
            if m_gb: rows.append(("Video Memory (VRAM)", m_gb.group(1).upper()))
            rows.append(("Interface", "PCI Express 4.0 / 5.0 x16"))
            rows.append(("Features", "Ray Tracing & Upscaling (DLSS / FSR)"))
    elif cat == "ram":
        gen = "DDR5" if "DDR5" in name.upper() else "DDR4"
        if lang == "ar":
            if m_gb: rows.append(("السعة", m_gb.group(1).upper()))
            rows.append(("الجيل", gen))
            if m_hz: rows.append(("السرعة / التردد", m_hz.group(1)))
        else:
            if m_gb: rows.append(("Capacity", m_gb.group(1).upper()))
            rows.append(("Memory Type", gen))
            if m_hz: rows.append(("Speed", m_hz.group(1)))
    elif cat == "ssd":
        iface = "SATA III" if "SATA" in name.upper() else ("PCIe 5.0 NVMe" if "Gen5" in name else "PCIe 4.0 NVMe M.2")
        if lang == "ar":
            if m_gb: rows.append(("السعة التخزينية", m_gb.group(1).upper()))
            rows.append(("واجهة التوصيل", iface))
            rows.append(("نوع القرص", "SSD فائق السرعة"))
        else:
            if m_gb: rows.append(("Storage Capacity", m_gb.group(1).upper()))
            rows.append(("Interface", iface))
            rows.append(("Drive Type", "Solid State Drive (SSD)"))
    elif cat == "mb":
        wifi = "WiFi مدمج" if "WIFI" in name.upper() or "AX" in name.upper() else "Ethernet LAN"
        if lang == "ar":
            rows.append(("نوع الذاكرة المدعوم", "DDR4" if "DDR4" in name.upper() else "DDR5"))
            rows.append(("الاتصال اللاسلكي", wifi))
            rows.append(("فتحات التوسعة", "PCIe x16 + M.2 NVMe"))
        else:
            rows.append(("Memory Support", "DDR4" if "DDR4" in name.upper() else "DDR5"))
            rows.append(("Networking", "Built-in WiFi" if "WIFI" in wifi else "Ethernet LAN"))
            rows.append(("Expansion Slots", "PCIe x16 + M.2 NVMe"))
    elif cat == "psu":
        if lang == "ar":
            if m_w: rows.append(("القدرة الكهربائية", m_w.group(1)))
            rows.append(("كفاءة الطاقة", "80+ Gold / Platinum" if ("Gold" in name or "Platinum" in name) else "كفاءة عالية"))
            rows.append(("نظام الكابلات", "معياري بالكامل / ATX 3.0"))
        else:
            if m_w: rows.append(("Wattage", m_w.group(1)))
            rows.append(("Efficiency Rating", "80+ Gold / Platinum" if ("Gold" in name or "Platinum" in name) else "High Efficiency"))
            rows.append(("Cabling", "Modular / ATX Ready"))
    elif cat == "monitor":
        panel = "OLED" if "OLED" in name.upper() else "Fast IPS"
        res = "4K UHD (3840×2160)" if "4K" in name else ("1080p FHD (1920×1080)" if "24" in name else "1440p QHD (2560×1440)")
        if lang == "ar":
            if m_in: rows.append(("مقاس الشاشة", m_in.group(1).replace('″', ' بوصة').replace('"', ' بوصة')))
            rows.append(("نوع اللوحة", panel))
            rows.append(("دقة الشاشة", res))
            if m_hz: rows.append(("معدل التحديث", m_hz.group(1)))
        else:
            if m_in: rows.append(("Screen Size", m_in.group(1)))
            rows.append(("Panel Type", panel))
            rows.append(("Resolution", res))
            if m_hz: rows.append(("Refresh Rate", m_hz.group(1)))
    elif cat == "keyboard":
        conn = "لاسلكي / Bluetooth / USB-C" if "Wireless" in name or "Pro" in name else "سلكي USB"
        if lang == "ar":
            rows.append(("نوع المفاتيح", "ميكانيكية / سريعة الاستجابة"))
            rows.append(("طريقة التوصيل", conn))
            rows.append(("الإضاءة", "RGB قابلة للتخصيص"))
        else:
            rows.append(("Switch Type", "Mechanical / Rapid Trigger"))
            rows.append(("Connectivity", "Wireless / USB-C" if "لاسلكي" in conn else "Wired USB"))
            rows.append(("Backlight", "Customizable RGB"))
    elif cat == "mouse":
        conn = "لاسلكي منخفض التأخير" if ("Wireless" in name or "Pro" in name or "Superlight" in name) else "سلكي خفيف"
        if lang == "ar":
            rows.append(("طريقة التوصيل", conn))
            rows.append(("الدقة القصوى", "حتى 32000 DPI"))
            rows.append(("التصميم", "مريح وخفيف الوزن للألعاب"))
        else:
            rows.append(("Connectivity", "Low-Latency Wireless" if "لاسلكي" in conn else "Lightweight Wired"))
            rows.append(("Max Sensor DPI", "Up to 32,000 DPI"))
            rows.append(("Design", "Ergonomic Lightweight"))
    elif cat == "headset":
        conn = "لاسلكي / Bluetooth / 2.4GHz" if "Wireless" in name or "Pro" in name or "MAX" in name else "سلكي 3.5mm / USB"
        if lang == "ar":
            rows.append(("طريقة التوصيل", conn))
            rows.append(("نوع الصوت", "صوت محيطي واضح للألعاب"))
            rows.append(("الميكروفون", "ميكروفون عازل للضوضاء"))
        else:
            rows.append(("Connectivity", "Wireless / 2.4GHz / BT" if "لاسلكي" in conn else "Wired 3.5mm / USB"))
            rows.append(("Audio", "Spatial Surround Sound"))
            rows.append(("Microphone", "Noise-Cancelling Mic"))
    return rows


@app.route("/")
def home():
    t = T[get_lang()]
    deals = sorted([p for p in PRODUCTS if (p.get("monthly_deal") or p["old"]) and p["cat"] in CATEGORIES], key=lambda x: (0 if x.get("monthly_deal") else 1))[:4]
    pop = [p for p in PRODUCTS if p["pop"] and not p["used"] and p["cat"] in CATEGORIES][:4]
    new = [p for p in PRODUCTS if p["new"] and not p["used"] and p["cat"] in CATEGORIES][:4]
    old = [p for p in PRODUCTS if p["used"] and p["cat"] in CATEGORIES][:4]
    monitors = [p for p in PRODUCTS if p["cat"] == "monitor"][:4]
    kb_mouse = [p for p in PRODUCTS if p["cat"] in ("keyboard", "mouse")][:4]
    headsets = [p for p in PRODUCTS if p["cat"] == "headset"][:4]
    return render_template("home.html", active="home", sections=[
        (t["sec_deals"], deals, url_for("deals")),
        (t["sec_pop"], pop, url_for("popular")),
        (t["sec_new"], new, url_for("new")),
        (t["sec_used"], old, url_for("used")),
        (t["sec_monitors"], monitors, url_for("monitors_page")),
        (t["sec_kb_mouse"], kb_mouse, url_for("peripherals_page")),
        (t["sec_headsets"], headsets, url_for("headsets_page")),
    ])


@app.route("/monitors")
def monitors_page():
    return page(T[get_lang()]["sec_monitors"], [p for p in PRODUCTS if p["cat"] == "monitor"], "monitors")


@app.route("/peripherals")
def peripherals_page():
    return page(T[get_lang()]["sec_kb_mouse"], [p for p in PRODUCTS if p["cat"] in ("keyboard", "mouse")], "peripherals")


@app.route("/headsets")
def headsets_page():
    return page(T[get_lang()]["sec_headsets"], [p for p in PRODUCTS if p["cat"] == "headset"], "headsets")


@app.route("/about")
def about():
    return render_template("about.html", active="about")


@app.route("/new")
def new():
    return page(T[get_lang()]["new"], [p for p in PRODUCTS if p["new"] and not p["used"]], "new")


@app.route("/popular")
def popular():
    return page(T[get_lang()]["popular"], [p for p in PRODUCTS if p["pop"] and not p["used"]], "popular")


@app.route("/deals")
def deals():
    t = T[get_lang()]
    items = [p for p in PRODUCTS if p.get("monthly_deal") or p["old"]]
    items.sort(key=lambda p: (0 if p.get("monthly_deal") else 1, p["id"]))
    title = f"{t['deals']} · {t['monthly_badge']} ({current_month_key()})"
    return page(title, items, "deals")


@app.route("/used")
def used():
    return page(T[get_lang()]["used_title"], [p for p in PRODUCTS if p["used"]], "used")


@app.route("/category/<cat>")
def category(cat):
    if cat not in CATEGORIES:
        abort(404)
    return page(cat_name(cat), [p for p in PRODUCTS if p["cat"] == cat and not p["used"]], cat)


@app.route("/search")
def search():
    q, cat = request.args.get("q", "").strip().lower(), request.args.get("cat", "all")
    res = [p for p in PRODUCTS if (not q or q in (p["name"] + p["desc"]).lower())
           and (cat in ("all", "") or (cat == "used" and p["used"]) or p["cat"] == cat)]
    return page(f"{T[get_lang()]['search_res']} ({len(res)})", res, "search")


@app.route("/product/<int:pid>")
def product(pid):
    if pid not in BY_ID:
        abort(404)
    p = BY_ID[pid]
    lang = get_lang()
    specs = get_specs(p, lang)
    sug_same = [x for x in PRODUCTS if x["cat"] == p["cat"] and x["id"] != pid][:6]
    sug_kb_mouse = [x for x in PRODUCTS if x["cat"] in ("keyboard", "mouse") and x["id"] != pid][:6]
    sug_mon_hs = [x for x in PRODUCTS if x["cat"] in ("monitor", "headset") and x["id"] != pid][:6]
    return render_template("product.html", p=p, specs=specs,
                           sug_same=sug_same, sug_kb_mouse=sug_kb_mouse, sug_mon_hs=sug_mon_hs,
                           active="")


@app.route("/cart")
def cart():
    items, total = cart_items()
    return render_template("cart.html", items=items, total=total, active="cart")


@app.post("/add/<int:pid>")
def add(pid):
    if pid not in BY_ID:
        abort(404)
    c = session.get("cart", {})
    c[str(pid)] = c.get(str(pid), 0) + 1
    session["cart"] = c
    msg = f"Added «{p_name(BY_ID[pid])}» to cart" if get_lang() == "en" else f"تمت إضافة «{BY_ID[pid]['name']}» إلى السلة"
    flash(msg)
    return redirect(request.referrer or url_for("cart"))


@app.post("/change/<int:pid>/<int(signed=True):d>")
def change(pid, d):
    if d not in (1, -1):
        abort(400)
    c = session.get("cart", {})
    if str(pid) in c:
        c[str(pid)] += d
        if c[str(pid)] <= 0:
            del c[str(pid)]
    session["cart"] = c
    return redirect(url_for("cart"))


@app.post("/remove/<int:pid>")
def remove(pid):
    c = session.get("cart", {})
    c.pop(str(pid), None)
    session["cart"] = c
    return redirect(url_for("cart"))


@app.post("/checkout")
def checkout():
    if not session.get("user"):
        flash("Please sign in first to complete your order" if get_lang() == "en" else "سجّل الدخول أولاً لإتمام الطلب")
        return redirect(url_for("login"))
    if not cart_items()[0]:
        flash("Your cart is empty" if get_lang() == "en" else "سلتك فارغة")
        return redirect(url_for("cart"))
    session["cart"] = {}
    order_no = random.randint(10000, 99999)
    flash(f"Order #{order_no} received! Thank you for shopping with POWER TECH." if get_lang() == "en"
          else f"تم استلام طلبك رقم #{order_no}، شكراً لتسوقك من POWER TECH!")
    return redirect(url_for("home"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        e = request.form["email"].strip().lower()
        u = USERS.get(e)
        if u and check_password_hash(u["pw"], request.form["pw"]):
            lang, cart = get_lang(), session.get("cart", {})
            session.clear()
            session["lang"], session["cart"] = lang, cart
            session["user"] = u["name"]
            session["email"] = e
            flash("Signed in successfully" if get_lang() == "en" else "تم تسجيل الدخول بنجاح")
            return redirect(url_for("home"))
        flash("Invalid email or password" if get_lang() == "en" else "البريد الإلكتروني أو كلمة المرور غير صحيحة")
    return render_template("auth.html", mode="login", active="")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        e, n, pw = request.form["email"].strip().lower(), request.form["name"].strip(), request.form["pw"]
        if e in USERS or e == OWNER_EMAIL:
            flash("Email already registered, please sign in" if get_lang() == "en" else "هذا البريد مسجّل مسبقاً، سجّل الدخول بدلاً من ذلك")
        elif len(pw) < 6 or not n:
            flash("Name is required and password must be at least 6 characters" if get_lang() == "en" else "الاسم مطلوب وكلمة المرور 6 أحرف على الأقل")
        else:
            USERS[e] = {"name": n, "pw": generate_password_hash(pw)}
            save("users.json", USERS)
            session["user"] = n
            session["email"] = e
            flash("Account created! Welcome." if get_lang() == "en" else "تم إنشاء حسابك بنجاح، أهلاً بك!")
            return redirect(url_for("home"))
    return render_template("auth.html", mode="register", active="")


@app.route("/logout")
def logout():
    session.pop("user", None)
    session.pop("email", None)
    flash("Signed out" if get_lang() == "en" else "تم تسجيل الخروج")
    return redirect(url_for("home"))


@app.route("/settings")
def settings():
    return render_template("settings.html", active="settings")


@app.route("/support", methods=["GET", "POST"])
def support():
    if request.method == "POST":
        t = {k: request.form.get(k, "").strip()[:1000] for k in ("name", "email", "kind", "msg")}
        if not t["name"] or "@" not in t["email"] or not t["msg"]:
            flash("Please fill in all fields" if get_lang() == "en" else "الرجاء تعبئة جميع الحقول")
            return redirect(url_for("support"))
        t["ts"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        TICKETS.append(t)
        save("tickets.json", TICKETS)
        flash(f"Ticket #{len(TICKETS)} received. Our team will reply soon." if get_lang() == "en"
              else f"تم استلام طلبك رقم #{len(TICKETS)} وسيتواصل معك فريق الدعم قريباً")
        return redirect(url_for("support"))
    return render_template("support.html", active="support")



# ---------------- لوحة المالك (للمالك فقط) ----------------
def require_owner():
    if not is_owner():
        flash("هذه الصفحة مخصصة للمالك فقط" if get_lang() == "ar" else "Owner access only")
        abort(403)


@app.route("/admin/tickets")
def admin_tickets():
    require_owner()
    return render_template("admin_tickets.html", tickets=list(enumerate(TICKETS, 1))[::-1], active="admin_tickets")


@app.route("/admin/products")
def admin_products():
    require_owner()
    all_cats = {**{k: (v[0], v[1]) for k, v in CATEGORIES.items()}, **ACC_NAMES}
    return render_template("admin_products.html", products=PRODUCTS, all_cats=all_cats, active="admin_products")


@app.post("/admin/products/add")
def admin_add_product():
    require_owner()
    name = request.form.get("name", "").strip()
    cat = request.form.get("cat", "cpu").strip()
    desc = request.form.get("desc", "").strip() or name
    try:
        price = int(float(request.form.get("price", 0)))
    except ValueError:
        price = 0
    try:
        old = int(float(request.form.get("old", 0) or 0))
    except ValueError:
        old = 0
    cond = request.form.get("cond", "").strip()
    is_new = request.form.get("is_new") == "on"
    is_pop = request.form.get("is_pop") == "on"
    is_used = request.form.get("is_used") == "on"

    if not name or price <= 0:
        flash("الرجاء إدخال اسم المنتج وسعر صحيح" if get_lang() == "ar" else "Please enter product name and valid price")
        return redirect(url_for("admin_products"))

    next_id = max([p["id"] for p in BASE_PRODUCTS + CUSTOM_PRODUCTS] + list(DELETED_IDS) + [0]) + 1
    np = {
        "id": next_id,
        "cat": cat,
        "name": name,
        "price": price,
        "desc": desc,
        "old": old,
        "cond": cond if is_used else "",
        "new": is_new,
        "pop": is_pop,
        "used": is_used,
    }
    CUSTOM_PRODUCTS.append(np)
    save("custom_products.json", CUSTOM_PRODUCTS)

    # Optional image upload
    img_file = request.files.get("image")
    if img_file and img_file.filename:
        ext = valid_image(img_file)
        if ext:
            img_file.save(os.path.join(IMAGE_DIR, f"{next_id}{ext}"))

    sync_products()
    log_activity(f"تمت إضافة المنتج «{name}» (${price})", f"Added product «{name}» (${price})")
    flash(f"تمت إضافة «{name}» بنجاح!" if get_lang() == "ar" else f"Added «{name}» successfully!")
    return redirect(url_for("admin_products"))


@app.route("/admin/products/edit/<int:pid>", methods=["GET", "POST"])
def admin_edit_product(pid):
    require_owner()
    p = BY_ID.get(pid)
    if not p:
        abort(404)
    all_cats = {**{k: (v[0], v[1]) for k, v in CATEGORIES.items()}, **ACC_NAMES}
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        cat = request.form.get("cat", p["cat"]).strip()
        desc = request.form.get("desc", "").strip() or name
        try:
            price = int(float(request.form.get("price", p["price"])))
        except ValueError:
            price = p["price"]
        try:
            old = int(float(request.form.get("old", 0) or 0))
        except ValueError:
            old = 0
        cond = request.form.get("cond", "").strip()
        is_new = request.form.get("is_new") == "on"
        is_pop = request.form.get("is_pop") == "on"
        is_used = request.form.get("is_used") == "on"
        if name and price > 0:
            EDITED_PRODUCTS[str(pid)] = {
                "cat": cat, "name": name, "price": price, "desc": desc,
                "old": old, "cond": cond if is_used else "",
                "new": is_new, "pop": is_pop, "used": is_used,
            }
            save("edited_products.json", EDITED_PRODUCTS)
            img_file = request.files.get("image")
            if img_file and img_file.filename:
                ext = valid_image(img_file)
                if ext:
                    for old_ext in (".jpg", ".jpeg", ".png", ".webp", ".JPG", ".PNG"):
                        old_p = os.path.join(IMAGE_DIR, f"{pid}{old_ext}")
                        if os.path.exists(old_p):
                            os.remove(old_p)
                    img_file.save(os.path.join(IMAGE_DIR, f"{pid}{ext}"))
            sync_products()
            log_activity(f"تم تعديل المنتج «{name}» (${price})", f"Edited product «{name}» (${price})")
            flash(f"تم حفظ تعديلات «{name}» بنجاح!" if get_lang() == "ar" else f"Updated «{name}» successfully!")
            return redirect(url_for("admin_products"))
    return render_template("admin_product_edit.html", p=p, all_cats=all_cats, active="admin_products")


@app.post("/admin/products/delete/<int:pid>")
def admin_delete_product(pid):
    require_owner()
    p = BY_ID.get(pid)
    if p:
        DELETED_IDS.add(pid)
        save("deleted_products.json", sorted(DELETED_IDS))
        # Remove from custom list if present
        CUSTOM_PRODUCTS[:] = [x for x in CUSTOM_PRODUCTS if x["id"] != pid]
        save("custom_products.json", CUSTOM_PRODUCTS)
        sync_products()
        log_activity(f"تم حذف المنتج «{p['name']}»", f"Deleted product «{p['name']}»")
        flash(f"تم حذف «{p['name']}»" if get_lang() == "ar" else f"Deleted «{p['name']}»")
    return redirect(request.referrer or url_for("admin_products"))


@app.route("/admin/staff")
def admin_staff():
    require_owner()
    return render_template("admin_staff.html", staff=STAFF, activity=ACTIVITY, active="admin_staff")


@app.post("/admin/staff/add")
def admin_staff_add():
    require_owner()
    name = request.form.get("name", "").strip()
    role = request.form.get("role", "").strip()
    shift = request.form.get("shift", "").strip() or "صباحي (9ص - 5م)"
    if name and role:
        sid = max([s["id"] for s in STAFF] + [0]) + 1
        STAFF.append({"id": sid, "name": name, "role": role, "shift": shift, "status": "active", "tasks": 0, "last_seen": "الآن"})
        save("staff.json", STAFF)
        log_activity(f"تمت إضافة الموظف «{name}» ({role})", f"Added staff «{name}» ({role})")
        flash("تمت إضافة الموظف" if get_lang() == "ar" else "Staff member added")
    return redirect(url_for("admin_staff"))


@app.post("/admin/staff/status/<int:sid>")
def admin_staff_status(sid):
    require_owner()
    cycle = {"active": "break", "break": "offline", "offline": "active"}
    for s in STAFF:
        if s["id"] == sid:
            s["status"] = cycle.get(s["status"], "active")
            s["last_seen"] = "الآن"
            save("staff.json", STAFF)
            log_activity(f"تحديث حالة الموظف «{s['name']}» إلى {s['status']}", f"Updated «{s['name']}» status to {s['status']}")
            break
    return redirect(url_for("admin_staff"))


@app.route("/admin/staff/edit/<int:sid>", methods=["GET", "POST"])
def admin_staff_edit(sid):
    require_owner()
    target = next((s for s in STAFF if s["id"] == sid), None)
    if not target:
        abort(404)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        role = request.form.get("role", "").strip()
        shift = request.form.get("shift", "").strip()
        status = request.form.get("status", target["status"])
        try:
            tasks = int(request.form.get("tasks", target["tasks"]))
        except ValueError:
            tasks = target["tasks"]
        if name and role:
            target["name"] = name
            target["role"] = role
            target["shift"] = shift or target["shift"]
            target["status"] = status if status in ("active", "break", "offline") else "active"
            target["tasks"] = max(0, tasks)
            target["last_seen"] = "الآن"
            save("staff.json", STAFF)
            log_activity(f"تم تعديل بيانات الموظف «{name}»", f"Edited staff «{name}»")
            flash(f"تم تحديث بيانات «{name}» بنجاح!" if get_lang() == "ar" else f"Updated «{name}» successfully!")
            return redirect(url_for("admin_staff"))
    return render_template("admin_staff_edit.html", s=target, active="admin_staff")


@app.post("/admin/staff/delete/<int:sid>")
def admin_staff_delete(sid):
    require_owner()
    target = next((s for s in STAFF if s["id"] == sid), None)
    if target:
        STAFF[:] = [s for s in STAFF if s["id"] != sid]
        save("staff.json", STAFF)
        log_activity(f"تمت إزالة الموظف «{target['name']}»", f"Removed staff «{target['name']}»")
        flash("تمت إزالة الموظف" if get_lang() == "ar" else "Staff member removed")
    return redirect(url_for("admin_staff"))


@app.route("/admin/camera")
def admin_camera():
    require_owner()
    owner_face = get_owner_face_file()
    owner_face_url = url_for("owner_face_image", v=random.randint(1, 999999)) if owner_face else None
    return render_template("admin_camera.html", cameras=CAMERAS, owner_face_url=owner_face_url,
                           owner_name=OWNER_NAME, owner_email=OWNER_EMAIL, active="admin_camera")


@app.route("/admin/camera/owner-face/image")
def owner_face_image():
    require_owner()
    name = get_owner_face_file()
    if not name:
        abort(404)
    return send_file(os.path.join(PRIVATE_DIR, name))


@app.post("/admin/camera/owner-face")
def admin_camera_owner_face():
    require_owner()
    f = request.files.get("face")
    if f and f.filename:
        ext = valid_image(f)
        if ext:
            for old_ext in (".jpg", ".jpeg", ".png", ".webp"):
                p = os.path.join(PRIVATE_DIR, f"owner_face{old_ext}")
                if os.path.exists(p):
                    os.remove(p)
            f.save(os.path.join(PRIVATE_DIR, f"owner_face{ext}"))
            log_activity("تم تحديث صورة المالك للتعرف على الوجه (إبراهيم محمد)", "Updated owner face reference photo")
            flash("تم حفظ صورة المالك بنجاح! يمكنك الآن تشغيل التعرف على الوجه." if get_lang() == "ar" else "Owner reference photo saved!")
        else:
            flash("صيغة غير مدعومة (اختر JPG أو PNG أو WEBP)" if get_lang() == "ar" else "Unsupported image format")
    return redirect(url_for("admin_camera"))


@app.post("/admin/camera/owner-face/delete")
def admin_camera_owner_face_delete():
    require_owner()
    for old_ext in (".jpg", ".jpeg", ".png", ".webp"):
        p = os.path.join(PRIVATE_DIR, f"owner_face{old_ext}")
        if os.path.exists(p):
            os.remove(p)
    flash("تم حذف صورة المالك المرجعية" if get_lang() == "ar" else "Owner reference photo removed")
    return redirect(url_for("admin_camera"))


@app.post("/admin/camera/add")
def admin_camera_add():
    require_owner()
    name = request.form.get("name", "").strip()
    location = request.form.get("location", "").strip() or "الفرع الرئيسي"
    url = request.form.get("url", "").strip()
    if name:
        cid = max([c["id"] for c in CAMERAS] + [0]) + 1
        CAMERAS.append({"id": cid, "name": name, "location": location, "url": url})
        save("cameras.json", CAMERAS)
        log_activity(f"تمت إضافة كاميرا «{name}»", f"Added camera «{name}»")
        flash("تمت إضافة الكاميرا بنجاح" if get_lang() == "ar" else "Camera added successfully")
    return redirect(url_for("admin_camera"))


@app.post("/admin/camera/delete/<int:cid>")
def admin_camera_delete(cid):
    require_owner()
    target = next((c for c in CAMERAS if c["id"] == cid), None)
    if target:
        CAMERAS[:] = [c for c in CAMERAS if c["id"] != cid]
        save("cameras.json", CAMERAS)
        log_activity(f"تمت إزالة كاميرا «{target['name']}»", f"Removed camera «{target['name']}»")
        flash("تمت إزالة الكاميرا" if get_lang() == "ar" else "Camera removed")
    return redirect(url_for("admin_camera"))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
