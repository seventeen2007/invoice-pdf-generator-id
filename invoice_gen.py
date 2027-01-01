#!/usr/bin/env python3
"""Invoice PDF Generator ID - Indonesian freelance/UMKM invoice generator.

  * Reads an invoice spec from JSON or CSV (one row per line item)
  * Computes line totals, item & invoice discounts, PPN/tax, shipping, grand total
  * Formats amounts as Indonesian Rupiah (Rp 1.250.000) and writes the total in words (terbilang)
  * Invoice numbering INV-YYYYMMDD-XXX (auto-incremented per day with a counter file)
  * Renders a print-ready, self-contained HTML invoice (A4) with an Indonesian bank transfer /
    e-wallet payment section, and a PDF via headless Chrome/Chromium, wkhtmltopdf or WeasyPrint

Bahasa Indonesia: pembuat invoice untuk freelancer dan UMKM, lengkap dengan
diskon, PPN, terbilang, dan informasi pembayaran transfer bank / e-wallet.

Author: Alfin Nafiis Nasrullah - https://github.com/seventeen2007
License: MIT
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
from decimal import Decimal, ROUND_HALF_UP

__version__ = "1.0.0"


class InvoiceError(Exception):
    pass


# ------------------------------------------------------------------ helpers
def D(value) -> Decimal:
    if value is None or value == "":
        return Decimal(0)
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    s = str(value).strip().lower().replace("rp", "").replace(" ", "")
    s = s.replace(",-", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+(,\d+)?", s):
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return Decimal(s)
    except Exception as exc:
        raise InvoiceError(f"Angka tidak valid: {value}") from exc


def rupiah_round(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupiah(amount) -> str:
    n = rupiah_round(D(amount))
    sign = "-" if n < 0 else ""
    return f"{sign}Rp {abs(n):,}".replace(",", ".")


def format_qty(q: Decimal) -> str:
    if q == q.to_integral_value():
        return str(int(q))
    return str(q.normalize()).replace(".", ",")


SATUAN = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh", "sebelas"]


def terbilang(n: int) -> str:
    n = int(n)
    if n < 0:
        return "minus " + terbilang(-n)
    if n < 12:
        return SATUAN[n]
    if n < 20:
        return terbilang(n - 10) + " belas"
    if n < 100:
        return (terbilang(n // 10) + " puluh " + terbilang(n % 10)).strip()
    if n < 200:
        return ("seratus " + terbilang(n - 100)).strip()
    if n < 1000:
        return (terbilang(n // 100) + " ratus " + terbilang(n % 100)).strip()
    if n < 2000:
        return ("seribu " + terbilang(n - 1000)).strip()
    for nilai, nama in ((1_000_000_000_000, "triliun"), (1_000_000_000, "miliar"), (1_000_000, "juta"), (1000, "ribu")):
        if n >= nilai:
            return (terbilang(n // nilai) + " " + nama + " " + terbilang(n % nilai)).strip()
    return ""


def terbilang_rupiah(n: int) -> str:
    words = " ".join(terbilang(int(n)).split()) or "nol"
    return words[:1].upper() + words[1:] + " rupiah"


BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
         "November", "Desember"]


def tanggal_id(d: dt.date) -> str:
    return f"{d.day} {BULAN[d.month - 1]} {d.year}"


def parse_date(value) -> dt.date:
    if isinstance(value, dt.date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise InvoiceError(f"Tanggal tidak valid: {value}")


def next_invoice_number(date: dt.date, counter_file: str) -> str:
    counters = {}
    if os.path.exists(counter_file):
        try:
            with open(counter_file, encoding="utf-8") as fh:
                counters = json.load(fh)
        except (ValueError, OSError):
            counters = {}
    key = date.strftime("%Y%m%d")
    counters[key] = int(counters.get(key, 0)) + 1
    os.makedirs(os.path.dirname(os.path.abspath(counter_file)), exist_ok=True)
    with open(counter_file, "w", encoding="utf-8") as fh:
        json.dump(counters, fh, indent=2)
    return f"INV-{key}-{counters[key]:03d}"


# ------------------------------------------------------------------ input
def load_spec(path: str) -> dict:
    if path.lower().endswith(".csv"):
        return load_csv_spec(path)
    with open(path, encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except ValueError as exc:
            raise InvoiceError(f"JSON tidak valid: {exc}") from exc


def load_csv_spec(path: str) -> dict:
    """CSV columns: section,key,value for metadata and item rows.

    Item rows use section=item with columns: description, qty, unit, unit_price, discount_percent.
    Metadata rows use section=meta|seller|client|payment with key/value.
    """
    spec: dict = {"items": [], "seller": {}, "client": {}, "payment": {}}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            section = (row.get("section") or "").strip().lower()
            if section == "item":
                spec["items"].append({
                    "description": row.get("description", ""),
                    "qty": row.get("qty", "1"),
                    "unit": row.get("unit", ""),
                    "unit_price": row.get("unit_price", "0"),
                    "discount_percent": row.get("discount_percent", "0"),
                })
            elif section in ("seller", "client", "payment"):
                spec[section][(row.get("key") or "").strip()] = (row.get("value") or "").strip()
            elif section in ("meta", ""):
                key = (row.get("key") or "").strip()
                if key:
                    spec[key] = (row.get("value") or "").strip()
    return spec


# ------------------------------------------------------------------ calculation
def compute_invoice(spec: dict, number: str | None = None, counter_file: str | None = None) -> dict:
    items_in = spec.get("items") or []
    if not items_in:
        raise InvoiceError("Invoice harus memiliki minimal satu item")
    items = []
    subtotal = 0
    for i, it in enumerate(items_in, 1):
        desc = str(it.get("description", "")).strip()
        if not desc:
            raise InvoiceError(f"Item #{i} tidak memiliki deskripsi")
        qty = D(it.get("qty", 1))
        price = D(it.get("unit_price", 0))
        if qty <= 0:
            raise InvoiceError(f"Item #{i}: qty harus lebih dari 0")
        if price < 0:
            raise InvoiceError(f"Item #{i}: harga tidak boleh negatif")
        gross = qty * price
        disc_pct = D(it.get("discount_percent", 0))
        disc_amt = D(it.get("discount", 0))
        if not (0 <= disc_pct <= 100):
            raise InvoiceError(f"Item #{i}: diskon persen harus 0-100")
        line_discount = gross * disc_pct / 100 + disc_amt
        total = rupiah_round(gross - line_discount)
        if total < 0:
            raise InvoiceError(f"Item #{i}: diskon melebihi harga")
        subtotal += total
        items.append({"no": i, "description": desc, "qty": qty, "unit": str(it.get("unit", "") or ""),
                      "unit_price": rupiah_round(price), "discount": rupiah_round(line_discount), "total": total})

    discount = D(spec.get("discount", 0))
    disc_pct = D(spec.get("discount_percent", 0))
    if not (0 <= disc_pct <= 100):
        raise InvoiceError("discount_percent harus 0-100")
    discount_total = rupiah_round(discount + Decimal(subtotal) * disc_pct / 100)
    if discount_total > subtotal:
        raise InvoiceError("Diskon melebihi subtotal")
    after_discount = subtotal - discount_total
    tax_percent = D(spec.get("tax_percent", 0))
    if tax_percent < 0:
        raise InvoiceError("tax_percent tidak boleh negatif")
    tax = rupiah_round(Decimal(after_discount) * tax_percent / 100)
    shipping = rupiah_round(D(spec.get("shipping", 0)))
    grand = after_discount + tax + shipping
    paid = rupiah_round(D(spec.get("amount_paid", 0)))

    issue = parse_date(spec.get("issue_date") or dt.date.today().isoformat())
    if spec.get("due_date"):
        due = parse_date(spec["due_date"])
    else:
        due = issue + dt.timedelta(days=int(D(spec.get("due_days", 7))))
    inv_no = number or spec.get("invoice_number")
    if not inv_no:
        inv_no = next_invoice_number(issue, counter_file) if counter_file else f"INV-{issue:%Y%m%d}-001"
    if not re.fullmatch(r"INV-\d{8}-\d{3,}", str(inv_no)):
        raise InvoiceError(f"Nomor invoice harus berformat INV-YYYYMMDD-XXX, diterima: {inv_no}")

    return {
        "invoice_number": inv_no,
        "issue_date": issue,
        "due_date": due,
        "seller": spec.get("seller") or {},
        "client": spec.get("client") or {},
        "payment": spec.get("payment") or {},
        "items": items,
        "subtotal": subtotal,
        "discount": discount_total,
        "discount_percent": disc_pct,
        "tax_percent": tax_percent,
        "tax": tax,
        "shipping": shipping,
        "grand_total": grand,
        "amount_paid": paid,
        "balance_due": grand - paid,
        "notes": spec.get("notes", ""),
        "status": spec.get("status", ""),
        "currency_words": terbilang_rupiah(grand),
    }


# ------------------------------------------------------------------ rendering
def _lines(block: dict, keys: list[tuple[str, str]]) -> str:
    out = []
    for key, label in keys:
        val = block.get(key)
        if val:
            prefix = f"{html.escape(label)}: " if label else ""
            out.append(f"<div>{prefix}{html.escape(str(val))}</div>")
    return "\n".join(out)


def render_html(inv: dict) -> str:
    e = html.escape
    seller, client, pay = inv["seller"], inv["client"], inv["payment"]
    rows = []
    for it in inv["items"]:
        qty = format_qty(it["qty"]) + (f" {e(it['unit'])}" if it["unit"] else "")
        disc = (f"<td class='num'>" + (f"- {rupiah(it['discount'])}" if it['discount'] else "-") + "</td>") if any(x["discount"] for x in inv["items"]) else ""
        rows.append(f"<tr><td class='c'>{it['no']}</td><td>{e(it['description'])}</td><td class='c'>{qty}</td>"
                    f"<td class='num'>{rupiah(it['unit_price'])}</td>{disc}<td class='num'>{rupiah(it['total'])}</td></tr>")
    has_item_disc = any(x["discount"] for x in inv["items"])
    totals = [f"<tr><td>Subtotal</td><td class='num'>{rupiah(inv['subtotal'])}</td></tr>"]
    if inv["discount"]:
        label = "Diskon" + (f" ({format_qty(inv['discount_percent'])}%)" if inv["discount_percent"] else "")
        totals.append(f"<tr><td>{label}</td><td class='num'>- {rupiah(inv['discount'])}</td></tr>")
    if inv["tax_percent"] or inv["tax"]:
        totals.append(f"<tr><td>PPN {format_qty(inv['tax_percent'])}%</td><td class='num'>{rupiah(inv['tax'])}</td></tr>")
    if inv["shipping"]:
        totals.append(f"<tr><td>Ongkos kirim</td><td class='num'>{rupiah(inv['shipping'])}</td></tr>")
    totals.append(f"<tr class='grand'><td>Total</td><td class='num'>{rupiah(inv['grand_total'])}</td></tr>")
    if inv["amount_paid"]:
        totals.append(f"<tr><td>Sudah dibayar</td><td class='num'>{rupiah(inv['amount_paid'])}</td></tr>")
        totals.append(f"<tr><td><b>Sisa tagihan</b></td><td class='num'><b>{rupiah(inv['balance_due'])}</b></td></tr>")

    pay_rows = []
    for bank in pay.get("banks", []) or []:
        pay_rows.append(f"<div class='pay-item'><b>{e(bank.get('bank', ''))}</b><br>No. Rek: <b>{e(str(bank.get('account', '')))}</b>"
                        f"<br>a.n. {e(bank.get('holder', ''))}</div>")
    for w in pay.get("ewallets", []) or []:
        pay_rows.append(f"<div class='pay-item'><b>{e(w.get('provider', ''))}</b><br>No.: <b>{e(str(w.get('number', '')))}</b>"
                        f"<br>a.n. {e(w.get('holder', ''))}</div>")
    if pay.get("bank"):
        pay_rows.append(f"<div class='pay-item'><b>{e(pay.get('bank'))}</b><br>No. Rek: <b>{e(str(pay.get('account', '')))}</b>"
                        f"<br>a.n. {e(pay.get('holder', ''))}</div>")
    pay_note = f"<p class='muted'>{e(pay['note'])}</p>" if pay.get("note") else ""
    status = f"<div class='status'>{e(inv['status'])}</div>" if inv.get("status") else ""
    notes = f"<div class='notes'><b>Catatan:</b><br>{e(inv['notes']).replace(chr(10), '<br>')}</div>" if inv.get("notes") else ""
    colspan = 6 if has_item_disc else 5

    return f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Invoice {e(inv['invoice_number'])}</title>
<style>
  @page {{ size: A4; margin: 14mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: "DejaVu Sans", Arial, Helvetica, sans-serif; color: #1f2937; margin: 0; background: #eef1f5; }}
  .page {{ background: #fff; max-width: 820px; margin: 24px auto; padding: 40px 44px; box-shadow: 0 2px 10px rgba(0,0,0,.08); position: relative; }}
  .top {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 3px solid #0f766e; padding-bottom: 16px; }}
  h1 {{ margin: 0; font-size: 34px; letter-spacing: 2px; color: #0f766e; }}
  .seller-name {{ font-size: 20px; font-weight: 700; }}
  .muted {{ color: #6b7280; font-size: 13px; }}
  .meta {{ text-align: right; font-size: 14px; }}
  .meta div {{ margin-top: 3px; }}
  .parties {{ display: flex; gap: 24px; margin: 22px 0; }}
  .parties > div {{ flex: 1; }}
  .label {{ font-size: 12px; text-transform: uppercase; letter-spacing: 1px; color: #0f766e; font-weight: 700; margin-bottom: 6px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 14px; }}
  th {{ background: #0f766e; color: #fff; padding: 9px 10px; text-align: left; }}
  td {{ padding: 9px 10px; border-bottom: 1px solid #e5e7eb; }}
  .num {{ text-align: right; white-space: nowrap; }}
  .c {{ text-align: center; }}
  th.num {{ text-align: right; }}
  .bottom {{ display: flex; gap: 24px; margin-top: 18px; }}
  .bottom .left {{ flex: 1.3; }}
  table.totals {{ flex: 1; }}
  table.totals td {{ border-bottom: 1px dashed #e5e7eb; }}
  tr.grand td {{ background: #f0fdfa; font-weight: 700; font-size: 16px; color: #0f766e; }}
  .terbilang {{ margin-top: 10px; font-style: italic; background: #f9fafb; padding: 8px 10px; border-left: 3px solid #0f766e; font-size: 13px; }}
  .pay {{ margin-top: 6px; }}
  .pay-item {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 8px 10px; margin-bottom: 8px; font-size: 13px; display: inline-block; min-width: 220px; margin-right: 8px; }}
  .notes {{ margin-top: 14px; font-size: 13px; }}
  .status {{ position: absolute; top: 150px; right: 60px; border: 3px solid #dc2626; color: #dc2626; font-weight: 700; padding: 4px 14px; transform: rotate(-12deg); opacity: .75; font-size: 20px; }}
  footer {{ margin-top: 28px; text-align: center; font-size: 12px; color: #9ca3af; }}
  .print-hint {{ text-align: center; margin: 12px; font-size: 13px; color: #6b7280; }}
  @media print {{ body {{ background: #fff; }} .page {{ box-shadow: none; margin: 0; max-width: none; padding: 0; }} .print-hint {{ display: none; }} }}
</style>
</head>
<body>
<div class="print-hint">Untuk menyimpan sebagai PDF: tekan Ctrl+P lalu pilih "Save as PDF". / To save as PDF: press Ctrl+P and choose "Save as PDF".</div>
<div class="page">
  {status}
  <div class="top">
    <div>
      <div class="seller-name">{e(seller.get('name', ''))}</div>
      <div class="muted">{_lines(seller, [('address', ''), ('phone', 'Telp'), ('email', 'Email'), ('website', '')])}</div>
    </div>
    <div class="meta">
      <h1>INVOICE</h1>
      <div><b>No:</b> {e(inv['invoice_number'])}</div>
      <div><b>Tanggal:</b> {tanggal_id(inv['issue_date'])}</div>
      <div><b>Jatuh tempo:</b> {tanggal_id(inv['due_date'])}</div>
    </div>
  </div>
  <div class="parties">
    <div>
      <div class="label">Ditagihkan kepada / Bill to</div>
      <div><b>{e(client.get('name', ''))}</b></div>
      {_lines(client, [('company', ''), ('address', ''), ('phone', 'Telp'), ('email', 'Email')])}
    </div>
  </div>
  <table>
    <thead><tr><th class="c">No</th><th>Deskripsi</th><th class="c">Qty</th><th class="num">Harga Satuan</th>
    {'<th class="num">Diskon</th>' if has_item_disc else ''}<th class="num">Jumlah</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <div class="bottom">
    <div class="left">
      <div class="label">Pembayaran / Payment</div>
      <div class="pay">{''.join(pay_rows) or '<span class="muted">-</span>'}</div>
      {pay_note}
      <div class="terbilang">Terbilang: {e(inv['currency_words'])}</div>
      {notes}
    </div>
    <table class="totals"><tbody>{''.join(totals)}</tbody></table>
  </div>
  <footer>Terima kasih atas kepercayaan Anda. &middot; Invoice dibuat dengan invoice-pdf-generator-id</footer>
</div>
</body>
</html>
"""


def find_pdf_engine() -> str | None:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        if shutil.which(name):
            return name
    if shutil.which("wkhtmltopdf"):
        return "wkhtmltopdf"
    try:
        import weasyprint  # type: ignore  # noqa: F401
        return "weasyprint"
    except ImportError:
        return None


def html_to_pdf(html_path: str, pdf_path: str, engine: str | None = None) -> str:
    engine = engine or find_pdf_engine()
    if not engine:
        raise InvoiceError("Tidak ada mesin PDF (Chrome/Chromium, wkhtmltopdf, WeasyPrint). "
                           "Buka file HTML lalu cetak ke PDF dari browser.")
    html_abs = os.path.abspath(html_path)
    pdf_abs = os.path.abspath(pdf_path)
    if engine == "wkhtmltopdf":
        cmd = ["wkhtmltopdf", "--quiet", html_abs, pdf_abs]
    elif engine == "weasyprint":
        cmd = [sys.executable, "-m", "weasyprint", html_abs, pdf_abs]
    else:
        cmd = [engine, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
               f"--print-to-pdf={pdf_abs}", "file://" + html_abs]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not os.path.exists(pdf_abs) or os.path.getsize(pdf_abs) == 0:
        raise InvoiceError(f"Gagal membuat PDF dengan {engine}: {proc.stderr.strip()[:300]}")
    return engine


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="invoice_gen.py",
                                description="Buat invoice Indonesia (HTML siap cetak + PDF) dari JSON atau CSV.")
    p.add_argument("spec", help="File spesifikasi invoice (.json atau .csv)")
    p.add_argument("-o", "--outdir", default="output", help="Folder keluaran (default: output)")
    p.add_argument("--number", help="Nomor invoice manual, format INV-YYYYMMDD-XXX")
    p.add_argument("--auto-number", action="store_true",
                   help="Buat nomor otomatis berurutan per hari (counter di <outdir>/.invoice-counter.json)")
    p.add_argument("--pdf", action="store_true", help="Buat PDF juga (butuh Chrome/Chromium, wkhtmltopdf, atau WeasyPrint)")
    p.add_argument("--no-pdf", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--engine", help="Paksa mesin PDF tertentu")
    p.add_argument("--json-summary", action="store_true", help="Cetak ringkasan perhitungan sebagai JSON")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        spec = load_spec(args.spec)
        os.makedirs(args.outdir, exist_ok=True)
        counter = os.path.join(args.outdir, ".invoice-counter.json") if args.auto_number else None
        inv = compute_invoice(spec, number=args.number, counter_file=counter)
        base = os.path.join(args.outdir, inv["invoice_number"])
        html_path = base + ".html"
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(render_html(inv))
        pdf_path = None
        engine = None
        if args.pdf and not args.no_pdf:
            pdf_path = base + ".pdf"
            engine = html_to_pdf(html_path, pdf_path, args.engine)
        summary = {k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in inv.items() if k != "items"}
        summary["items"] = [{**it, "qty": str(it["qty"])} for it in inv["items"]]
        with open(base + ".json", "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2, default=str)
        if args.json_summary:
            print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        else:
            print(f"Invoice {inv['invoice_number']}")
            print(f"  Subtotal   : {rupiah(inv['subtotal'])}")
            if inv["discount"]:
                print(f"  Diskon     : - {rupiah(inv['discount'])}")
            if inv["tax"]:
                print(f"  PPN {format_qty(inv['tax_percent'])}%   : {rupiah(inv['tax'])}")
            if inv["shipping"]:
                print(f"  Ongkir     : {rupiah(inv['shipping'])}")
            print(f"  Total      : {rupiah(inv['grand_total'])}")
            print(f"  Terbilang  : {inv['currency_words']}")
            print(f"  HTML       : {html_path}")
            if pdf_path:
                print(f"  PDF        : {pdf_path} (via {engine})")
            elif args.pdf:
                pass
            else:
                eng = find_pdf_engine()
                print(f"  PDF        : jalankan ulang dengan --pdf" + (f" (mesin tersedia: {eng})" if eng else " (tidak ada mesin PDF; cetak HTML dari browser)"))
    except (InvoiceError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
