<div align="center">
# LAPO — ارکستراتور محلی پروژه با هوش مصنوعی
**ارکستراتور خودکار و فازبندی‌شده برای اجرای پروژه‌های واقعی روی مدل‌های محلی سازگار با OpenAI API**
[![Version](https://img.shields.io/badge/Release-v1.4.2-2563EB?style=flat-square)]([https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator)/releases/tag/v1.4.2)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Tests](https://img.shields.io/badge/Tests-152%20passed-16A34A?style=flat-square)](tests/)
[![Interface](https://img.shields.io/badge/Interface-Desktop%20GUI%20%2B%20CLI-0F766E?style=flat-square)](#شروع-سریع)
**[English](README.md)** | **فارسی** | **[تاریخچه تغییرات (Changelog)](CHANGELOG.md)**
</div>
---
<div dir="rtl">
## معرفی
**LAPO (Local AI Project Orchestrator)** سرورهای استنتاج محلی سازگار با OpenAI API (مانند **Strata Engine**، **llama.cpp**، **Ollama** و **LM Studio**) را به یک عامل مهندسی نرم‌افزار پایدار و قابل‌اعتماد تبدیل می‌کند که می‌تواند جلسات چندساعته و چندفازی را روی کدبیس‌های واقعی و بدون نیاز به نظارت مداوم اجرا کند.
به‌جای اینکه مدل محلی فایل‌های بزرگ را خراب کند، دچار سرریز کانتکست شود یا بدون پاس شدن تست‌ها پایان کار را اعلام کند، LAPO با **برنامه فازبندی‌شده**، **پچ اتمی چندبخشی**، **گیت‌های اعتبارسنجی واقعی**، **قفل‌گذاری فایل‌ها** و **بکاپ/بازگشت فوری** مسیر اجرا را کنترل می‌کند.
---
## قابلیت‌های کلیدی
| بخش | امکانات ارائه‌شده در LAPO |
| :--- | :--- |
| **اجرای فازبندی‌شده و Phase Gate** | مدیریت برنامه چندفازی (`phase_execution_plan.json`)، اجرای خودکار چک‌های هر فاز (`run_checks` مانند `tsc`، `eslint` و `pytest`) و قفل‌گذاری اتمی فایل‌های تکمیل‌شده (`locks.json`) هنگام `complete_phase`. |
| **ویرایش امن فایل‌های بزرگ** | ابزارهای `patch_file`، `multi_patch_file` (اعمال چند پچ اتمی روی فایل‌های ۵۰ تا ۱۰۰ کیلوبایتی بدون بازنویسی کامل) و `append_file` همراه با **Large-File Rewrite Guard**، **Shrink Guard** و بکاپ خودکار پیش از هر ویرایش. |
| **مدیریت کانتکست و گاردهای پایداری** | حذف متن تفکر (`reasoning`) از نوبت‌های قدیمی، خلاصه‌سازی هوشمند نوشتن فایل‌های بزرگ با رسید وضعیت دقیق (`WRITE STATUS: PENDING / SUCCESS`) و خلاصه نمادها، به همراه گاردهای **Thought Watchdog**، **Anti-Thrashing** و **Read/Probe Stall**. |
| **سیستم Skill فقط‌خواندنی** | ابزارهای `list_skills` و `read_skill` با خواندن تکه‌تکه خطوط، خروجی یکدست `read_paths`، پشتیبانی از نام یکتای فایل، اعلام `candidates` در حالت ابهام و مسدودسازی کامل Path Traversal. |
| **امنیت ترمینال و Failover پروکسی** | سه سطح دسترسی ترمینال (`restricted`، `approved_full_access` و `trusted_full_access`)، محافظت از فایل‌های قفل‌شده (`auto_restore` / `warn_only` / `quarantine`)، پوشش UTF-8 برای PowerShell در ویندوز، ذخیره لاگ‌های بلند در فایل و سوئیچ خودکار پروکسی اصلی/پشتیبان با دور زدن خودکار آدرس‌های لوکال و LAN. |
| **اسنپ‌شات و بازگشت (Rollback)** | بکاپ خودکار در پایان هر فاز (Milestone) + بکاپ دوره‌ای زمان‌بندی‌شده (پیش‌فرض هر ۳۰ دقیقه) همراه با بازگشت آنی و ساخت خودکار نسخه ایمن `pre_rollback`. |
| **پروفایل‌های HotRod برای Strata** | پروفایل‌های آماده اجرا (`gyro_m_256k_native`، `gyro_m_512k`، `coder_iq1_m_128k`، `coder_iq1_m_64k` و `coder_iq1_m_64k_mtp_int8`) با تله‌متری زنده موتور. |
---
## تغییرات نسخه v1.4.2
- **آستانه قابل‌تنظیم کامپکت نوشتن فایل (`write_compaction_min_chars` با پیش‌فرض `4000`):** فایل‌های کوچک نوشته‌شده را کامل در تاریخچه نگه می‌دارد تا مدل بلافاصله مجبور به `read_file` مجدد نشود، بدون آنکه آستانه Compaction کلی کانتکست (`compaction_threshold_pct`) تغییر کند.
- **اعتبارسنجی ساختاریافته پارامترها:** جایگزینی خطاهای خام `KeyError` پایتون با خطاهای استاندارد JSON (`missing_required_parameter`، `invalid_parameter_type`، `invalid_parameter_value`) در تمام ابزارهای ویرایش فایل و Skill.
- **یکپارچه‌سازی مسیرهای `list_skills` و `read_skill`:** تولید همیشگی `read_paths` (هم در ریشه و هم در زیرپوشه‌ها)، نرمال‌سازی امن `skills_root` برای یافتن نام یکتای فایل، برگرداندن `candidates` در صورت تشابه نام و جلوگیری قطعی از خروج از پوشه Skill.
- **شامل تمام اصلاحات v1.4.1:** رسیدهای دقیق `WRITE STATUS: PENDING / SUCCESS`، بررسی fingerprint پس از سبز شدن تست‌ها، ردیابی هش پراب‌ها و ذخیره `report_paths` در رابط کاربری.
---
## شروع سریع
### ۱. نصب از سورس
</div>
<div dir="ltr">
```bash
git clone [https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator).git
cd LAPO---Local-Ai-Project-Orchestrator
pip install -e .
```
</div>
<div dir="rtl">
یا فایل `.whl` آماده را مستقیماً از بخش [GitHub Releases]([https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator](https://github.com/Kingphoenix666/LAPO---Local-Ai-Project-Orchestrator)/releases/tag/v1.4.2) دریافت و نصب کنید.
### ۲. اجرای LAPO
</div>
<div dir="ltr">
```bash
lapo   # lapo_app:main
```
</div>
<div dir="rtl">
### ۳. اجرای تست‌های واحد
</div>
<div dir="ltr">
```bash
pytest -q
```
</div>
<div dir="rtl">
---
## تنظیمات کلیدی اجرا (`RuntimeConfig`)
رابط کاربری دسکتاپ و CLI هر دو از یک مدل تنظیمات واحد (`lapo/config.py`) استفاده می‌کنند که به‌ازای هر پروژه در `.orchestrator/project_settings.json` ذخیره می‌شود (کلیدهای API و اسرار هرگز روی دیسک ذخیره نمی‌شوند):
| پارامتر | پیش‌فرض | کاربرد |
| :--- | :--- | :--- |
| `context_setting` | `"auto"` | تشخیص خودکار سقف کانتکست موتور یا تعیین دستی (مانند `64K`، `256K`، `512K`). |
| `compaction_threshold_pct` | `0.75` | فعال‌سازی Compaction کلی مکالمه هنگام رسیدن به ۷۵٪ سقف کانتکست. |
| `write_compaction_min_chars` | `4000` | حداقل طول محتوای فایل نوشته‌شده برای خلاصه‌سازی در تاریخچه (`write_file` و `<file>`). |
| `large_file_rewrite_min_bytes` / `min_lines` | `15360` / `300` | آستانه محافظت از فایل‌های بزرگ در برابر بازنویسی کامل و هدایت به `multi_patch_file`. |
| `max_same_file_edits` / `max_read_probe_streak` | `4` / `6` | آستانه فعال‌سازی گاردهای Anti-Thrashing و Read/Probe Stall. |
| `terminal.profile` | `"restricted"` | پروفایل امنیتی ترمینال: `restricted`، `approved_full_access` یا `trusted_full_access`. |
| `terminal.locked_file_policy` | `"auto_restore"` | رفتار در برابر تغییر فایل قفل‌شده حین اجرای دستور ترمینال (`auto_restore`، `warn_only`، `quarantine`). |
| `backup.periodic_interval_value` | `30` دقیقه | بازه زمانی تهیه اسنپ‌شات دوره‌ای در کنار بکاپ اجباری پایان هر فاز. |
| `primary_proxy` / `fallback_proxy` | `None` | تست TCP و سوئیچ خودکار پروکسی برای زیرفرآیندها با دور زدن خودکار آدرس‌های محلی و LAN. |
---
## ساختار پوشه وضعیت پروژه
LAPO تمام داده‌های کنترلی خود را تمیز و جداگانه داخل پوشه `.orchestrator/` در پروژه هدف نگه می‌دارد:
</div>
<div dir="ltr">
```text
<workspace>/
└── .orchestrator/
    ├── project_settings.json       # تنظیمات پروژه (بدون کلید API)
    ├── phase_execution_plan.json   # برنامه فازها، دستورات تست و وضعیت
    ├── locks.json                  # فهرست فایل‌های قفل‌شده هر فاز
    ├── journal.json                # تاریخچه قابل ادامه (Resume)
    ├── state.json                  # نقطه توقف و فاز فعال
    ├── usage.json                  # آمار مصرف توکن و صرفه‌جویی Compaction
    ├── backups/                    # بکاپ خودکار پیش از هر ویرایش فایل
    ├── logs/                       # خروجی بلند دستورات ترمینال
    └── reports/                    # گزارش‌ها و خروجی‌های اعتبارسنجی
```
</div>
<div dir="rtl">
---
## سازگاری با سرورهای مدل محلی
LAPO با هر سرور سازگار با **`/v1/chat/completions`** کار می‌کند؛ از جمله:
- **Strata Engine** (با تله‌متری بومی و پروفایل‌های آماده HotRod)
- **llama.cpp server**
- **Ollama**
- **LM Studio**
</div>
