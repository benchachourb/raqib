<div align="center">

# رقيب · Raqib

**يراقب المواقع ويحفظ سجلها ويكتب تقريرًا**<br>
Watches websites, keeps their history and reports downtime

[![Tests](https://github.com/benchachourb/raqib/actions/workflows/tests.yml/badge.svg)](https://github.com/benchachourb/raqib/actions/workflows/tests.yml)

<img src="screenshots/screenshot.webp" width="640" alt="رقيب · Raqib">

</div>

## ماذا يفعل

| | |
|---|---|
| **الفحص** | هل الموقع يعمل، وفي وقت معقول، وفيه النص المنتظر |
| **السجل** | يُحفظ في SQLite، وتُحسب نسبة التشغيل على آخر 1000 فحص |
| **التنبيه** | قرب انتهاء شهادة الأمان، وتقرير HTML |

## In English

- Checks status, response time and expected text.
- History in SQLite, certificate expiry warnings, an HTML report.
- Exits with code 1 when a site is down, so a scheduler can react.

## التشغيل · Run

Python 3.11+, standard library only.

```bash
python raqib.py sites.toml
python raqib.py sites.toml --every 300
pip install pytest && python -m pytest
```
