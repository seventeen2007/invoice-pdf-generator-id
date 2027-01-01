"""Unit tests for invoice-pdf-generator-id. Run: python -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import invoice_gen as ig  # noqa: E402

JSON_SAMPLE = os.path.join(ROOT, "samples", "invoice-contoh.json")
CSV_SAMPLE = os.path.join(ROOT, "samples", "invoice-contoh.csv")


class HelperTests(unittest.TestCase):
    def test_rupiah(self):
        self.assertEqual(ig.rupiah(50000), "Rp 50.000")
        self.assertEqual(ig.rupiah(1250000), "Rp 1.250.000")
        self.assertEqual(ig.D("Rp 50.000"), 50000)
        self.assertEqual(ig.D("1.250.000"), 1250000)

    def test_terbilang(self):
        self.assertEqual(ig.terbilang_rupiah(255716), "Dua ratus lima puluh lima ribu tujuh ratus enam belas rupiah")
        self.assertEqual(ig.terbilang_rupiah(1000), "Seribu rupiah")
        self.assertEqual(ig.terbilang_rupiah(11000), "Sebelas ribu rupiah")
        self.assertEqual(ig.terbilang_rupiah(1000000), "Satu juta rupiah")
        self.assertEqual(ig.terbilang_rupiah(0), "Nol rupiah")

    def test_tanggal(self):
        import datetime as dt
        self.assertEqual(ig.tanggal_id(dt.date(2027, 1, 8)), "8 Januari 2027")


class CalculationTests(unittest.TestCase):
    def test_json_totals(self):
        inv = ig.compute_invoice(ig.load_spec(JSON_SAMPLE))
        self.assertEqual([it["total"] for it in inv["items"]], [75000, 67500, 100000])
        self.assertEqual(inv["subtotal"], 242500)
        self.assertEqual(inv["discount"], 12125)
        self.assertEqual(inv["tax"], 25341)
        self.assertEqual(inv["grand_total"], 255716)
        self.assertEqual(inv["invoice_number"], "INV-20270101-001")
        self.assertEqual(inv["due_date"].isoformat(), "2027-01-08")

    def test_csv_totals(self):
        inv = ig.compute_invoice(ig.load_spec(CSV_SAMPLE))
        self.assertEqual(len(inv["items"]), 3)
        self.assertEqual(inv["subtotal"], 535000)
        self.assertEqual(inv["discount"], 10000)
        self.assertEqual(inv["shipping"], 15000)
        self.assertEqual(inv["grand_total"], 540000)
        self.assertEqual(inv["due_date"].isoformat(), "2027-01-09")
        self.assertEqual(inv["payment"]["bank"], "Bank Contoh")
        self.assertEqual(inv["invoice_number"], "INV-20270102-001")

    def test_amount_paid_balance(self):
        spec = ig.load_spec(JSON_SAMPLE)
        spec["amount_paid"] = 100000
        inv = ig.compute_invoice(spec)
        self.assertEqual(inv["balance_due"], 155716)

    def test_invalid_specs(self):
        with self.assertRaises(ig.InvoiceError):
            ig.compute_invoice({"items": []})
        with self.assertRaises(ig.InvoiceError):
            ig.compute_invoice({"items": [{"description": "x", "qty": 0, "unit_price": 1}]})
        with self.assertRaises(ig.InvoiceError):
            ig.compute_invoice({"items": [{"description": "x", "qty": 1, "unit_price": 1000}], "discount": 5000})
        with self.assertRaises(ig.InvoiceError):
            ig.compute_invoice({"items": [{"description": "x", "qty": 1, "unit_price": 1000}]}, number="123")

    def test_auto_numbering_increments_per_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            counter = os.path.join(tmp, "c.json")
            import datetime as dt
            self.assertEqual(ig.next_invoice_number(dt.date(2027, 1, 3), counter), "INV-20270103-001")
            self.assertEqual(ig.next_invoice_number(dt.date(2027, 1, 3), counter), "INV-20270103-002")
            self.assertEqual(ig.next_invoice_number(dt.date(2027, 1, 4), counter), "INV-20270104-001")


class RenderTests(unittest.TestCase):
    def test_html_contains_key_sections_and_escapes(self):
        spec = ig.load_spec(JSON_SAMPLE)
        spec["client"]["name"] = "<script>x</script>"
        out = ig.render_html(ig.compute_invoice(spec))
        for needle in ["INV-20270101-001", "Rp 255.716", "PPN 11%", "Terbilang", "Bank Contoh", "GoPay",
                       "Ditagihkan kepada", "@page"]:
            self.assertIn(needle, out)
        self.assertNotIn("<script>x</script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_cli_html_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, os.path.join(ROOT, "invoice_gen.py"), JSON_SAMPLE, "-o", tmp],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("Total      : Rp 255.716", p.stdout)
            self.assertTrue(os.path.exists(os.path.join(tmp, "INV-20270101-001.html")))
            with open(os.path.join(tmp, "INV-20270101-001.json"), encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["grand_total"], 255716)

    def test_cli_pdf_if_engine_available(self):
        if not ig.find_pdf_engine():
            self.skipTest("Tidak ada mesin PDF")
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, os.path.join(ROOT, "invoice_gen.py"), CSV_SAMPLE, "-o", tmp, "--pdf"],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            pdf = os.path.join(tmp, "INV-20270102-001.pdf")
            self.assertTrue(os.path.exists(pdf))
            with open(pdf, "rb") as fh:
                self.assertEqual(fh.read(5), b"%PDF-")


if __name__ == "__main__":
    unittest.main()
