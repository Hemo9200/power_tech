import io, os, sys, tempfile, unittest
os.environ.update(DATA_DIR=tempfile.mkdtemp(), SECRET_KEY="test", OWNER_EMAIL="owner@test.local", OWNER_PASSWORD="test-pass-123")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as m


class StoreTests(unittest.TestCase):
    def client(self, owner=False):
        c = m.app.test_client()
        c.get("/login")
        if owner:
            self.post(c, "/login", {"email": "owner@test.local", "pw": "test-pass-123"})
        return c

    def post(self, c, url, data=None):
        with c.session_transaction() as s:
            s["_csrf"] = "tok"
        return c.post(url, data={"_csrf": "tok", **(data or {})})

    def test_01(self):
        """التصفح|فتح الرئيسية والفئة والبحث|استجابة 200"""
        for u in ("/", "/category/cpu", "/search?q=ryzen", "/product/1"):
            self.assertEqual(self.client().get(u).status_code, 200)

    def test_02(self):
        """منتج غير موجود|فتح /product/99999|استجابة 404"""
        self.assertEqual(self.client().get("/product/99999").status_code, 404)

    def test_03(self):
        """السلة|إضافة منتج وزيادة كميته|الكمية 2"""
        c = self.client(); self.post(c, "/add/1"); self.post(c, "/change/1/1")
        with c.session_transaction() as s:
            self.assertEqual(s["cart"]["1"], 2)

    def test_04(self):
        """سلة فارغة|إتمام طلب بلا منتجات|رفض وتحويل للسلة"""
        r = self.post(self.client(owner=True), "/checkout")
        self.assertIn("/cart", r.headers["Location"])

    def test_05(self):
        """إتمام دون دخول|إرسال الطلب كزائر|تحويل للدخول"""
        self.assertIn("/login", self.post(self.client(), "/checkout").headers["Location"])

    def test_06(self):
        """التسجيل|إنشاء حساب جديد|حفظ تجزئة لا نص"""
        self.post(self.client(), "/register", {"name": "T", "email": "t@x.com", "pw": "secret123"})
        self.assertNotEqual(m.USERS["t@x.com"]["pw"], "secret123")

    def test_07(self):
        """الصلاحيات|فتح الإدارة دون حساب المالك|استجابة 403"""
        for u in ("/admin/staff", "/admin/tickets", "/admin/camera/owner-face/image"):
            self.assertEqual(self.client().get(u).status_code, 403)

    def test_08(self):
        """حماية CSRF|إرسال نموذج دون رمز|استجابة 400"""
        self.assertEqual(self.client().post("/add/1").status_code, 400)

    def test_09(self):
        """تذكرة فارغة|إرسال دعم دون حقول|رفض الحفظ"""
        n = len(m.TICKETS); self.post(self.client(), "/support"); self.assertEqual(len(m.TICKETS), n)

    def test_10(self):
        """تذاكر المالك|إرسال تذكرة ثم فتحها|ظهورها للمالك"""
        self.post(self.client(), "/support", {"name": "Ali", "email": "a@x.com", "msg": "hello-ticket"})
        self.assertIn("hello-ticket", self.client(owner=True).get("/admin/tickets").get_data(True))

    def test_11(self):
        """إضافة بعد حذف|حذف آخر منتج ثم إضافة غيره|ظهور الجديد"""
        c = self.client(owner=True)
        def add(n):
            self.post(c, "/admin/products/add", {"name": n, "price": "100", "cat": "cpu"})
            return m.CUSTOM_PRODUCTS[-1]["id"]
        self.post(c, f"/admin/products/delete/{add('A')}")
        self.assertIn(add("B"), m.BY_ID)

    def test_12(self):
        """ملف مزيف|رفع نص بامتداد jpg كصورة|رفض الملف"""
        self.post(self.client(owner=True), "/admin/camera/owner-face", {"face": (io.BytesIO(b"not an image"), "a.jpg")})
        self.assertIsNone(m.get_owner_face_file())

    def test_13(self):
        """العروض الشهرية|فحص سعر منتجات العرض|السعر أقل من القديم"""
        deals = [p for p in m.PRODUCTS if p["monthly_deal"]]
        self.assertTrue(deals and all(p["price"] < p["old"] for p in deals))


if __name__ == "__main__":
    unittest.main()
