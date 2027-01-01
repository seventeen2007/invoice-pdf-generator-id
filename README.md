# Invoice PDF Generator ID

**Pembuat invoice untuk freelancer dan UMKM Indonesia: diskon, PPN, terbilang, nomor INV-YYYYMMDD-XXX, HTML siap cetak dan PDF.**
Invoice generator for Indonesian freelancers and small businesses: discounts, PPN (VAT), amount in words, INV-YYYYMMDD-XXX numbering, print-ready HTML and PDF.

![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-green) ![License](https://img.shields.io/badge/license-MIT-lightgrey)

## Fitur / Features

- **Input JSON atau CSV / JSON or CSV input**: CSV memakai kolom `section,key,value` untuk data invoice dan `section=item` untuk baris item.
- **Perhitungan / Calculation**: total per baris, diskon per item (persen/nominal), diskon invoice (persen/nominal), PPN, ongkos kirim, uang muka/sudah dibayar, sisa tagihan. Pembulatan Rupiah setengah ke atas.
- **Format Rupiah**: `Rp 1.250.000`; harga input boleh `75000` atau `"Rp 50.000"`.
- **Terbilang**: total ditulis dalam kata, mis. *Dua ratus lima puluh lima ribu tujuh ratus enam belas rupiah*.
- **Penomoran / Numbering**: `INV-YYYYMMDD-XXX`, otomatis berurutan per hari dengan `--auto-number`, atau manual dengan `--number`.
- **Tanggal Indonesia**: *1 Januari 2027*; jatuh tempo otomatis `due_days` hari (default 7).
- **Bagian pembayaran / Payment section**: transfer bank dan e-wallet (GoPay, OVO, DANA, dll.).
- **HTML mandiri siap cetak A4** (Ctrl+P → Save as PDF) dan **PDF** otomatis jika ada Chrome/Chromium, wkhtmltopdf, atau WeasyPrint.
- Ringkasan perhitungan JSON untuk integrasi / JSON calculation summary for integrations.

## Instalasi / Install

```bash
git clone https://github.com/seventeen2007/invoice-pdf-generator-id.git
cd invoice-pdf-generator-id
```

Python 3.9+ pustaka standar. Untuk PDF otomatis, pasang salah satu: Google Chrome/Chromium, wkhtmltopdf, atau `pip install weasyprint`.
Python 3.9+ standard library. For automatic PDF, install one of: Google Chrome/Chromium, wkhtmltopdf, or `pip install weasyprint`.

## Penggunaan / CLI usage

```bash
# Dari JSON / From JSON
python3 invoice_gen.py samples/invoice-contoh.json -o output

# Dari CSV / From CSV
python3 invoice_gen.py samples/invoice-contoh.csv -o output

# Sekalian buat PDF / Also create the PDF
python3 invoice_gen.py samples/invoice-contoh.json -o output --pdf

# Nomor otomatis berurutan / Auto sequential numbering
python3 invoice_gen.py samples/invoice-contoh.csv -o output --auto-number

# Nomor manual / Manual number
python3 invoice_gen.py samples/invoice-contoh.json --number INV-20270101-007

# Ringkasan JSON / JSON summary
python3 invoice_gen.py samples/invoice-contoh.json --json-summary
```

## Format input / Input format

JSON ([samples/invoice-contoh.json](samples/invoice-contoh.json)):

```json
{
  "issue_date": "2027-01-01",
  "due_days": 7,
  "seller": {"name": "Alfin Digital Studio", "address": "Gresik, Jawa Timur"},
  "client": {"name": "Ibu Rina", "company": "Toko Kue Bu Rina"},
  "items": [
    {"description": "Perbaikan tombol WhatsApp & tautan rusak website", "qty": 1, "unit": "paket", "unit_price": 75000},
    {"description": "Desain banner promo media sosial", "qty": 3, "unit": "pcs", "unit_price": 25000, "discount_percent": 10}
  ],
  "discount_percent": 5,
  "tax_percent": 11,
  "payment": {
    "banks": [{"bank": "Bank Contoh", "account": "1234567890", "holder": "Alfin Nafiis Nasrullah"}],
    "ewallets": [{"provider": "GoPay", "number": "08xx-xxxx-xxxx", "holder": "Alfin Nafiis Nasrullah"}]
  }
}
```

CSV ([samples/invoice-contoh.csv](samples/invoice-contoh.csv)):

```csv
section,key,value,description,qty,unit,unit_price,discount_percent
meta,issue_date,2027-01-02,,,,,
meta,discount,10000,,,,,
seller,name,Alfin Digital Studio,,,,,
item,,,Servis laptop + instal ulang,2,unit,"Rp 150.000",
```

> Data rekening pada contoh hanyalah placeholder. Ganti dengan data Anda sendiri. / Account details in the samples are placeholders.

## Contoh output / Sample output

```text
Invoice INV-20270101-001
  Subtotal   : Rp 242.500
  Diskon     : - Rp 12.125
  PPN 11%   : Rp 25.341
  Total      : Rp 255.716
  Terbilang  : Dua ratus lima puluh lima ribu tujuh ratus enam belas rupiah
  HTML       : output/INV-20270101-001.html
  PDF        : output/INV-20270101-001.pdf (via google-chrome)
```

![Preview invoice](examples/preview-invoice-1.png)

File contoh: [examples/INV-20270101-001.html](examples/INV-20270101-001.html), [examples/INV-20270101-001.pdf](examples/INV-20270101-001.pdf).

## Tes / Tests

```bash
python3 -m unittest discover -s tests -v
```

11 tes mencakup format Rupiah, terbilang, perhitungan JSON & CSV, penomoran otomatis, validasi input, escaping HTML, CLI, dan pembuatan PDF (jika ada mesin PDF).
11 tests covering Rupiah formatting, terbilang, JSON & CSV calculation, auto numbering, input validation, HTML escaping, the CLI, and PDF generation (if a PDF engine exists).

## Lisensi / License

MIT - lihat [LICENSE](LICENSE).

---

Dibuat oleh / Built by **Alfin Nafiis Nasrullah** · [GitHub @seventeen2007](https://github.com/seventeen2007) · [Katalog & Jasa / Services](https://katalog-digital.apps.grok.bot)
