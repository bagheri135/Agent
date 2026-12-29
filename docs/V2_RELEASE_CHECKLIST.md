# چک‌لیست وضعیت انتشار نسخه ۲.۰ (`Agent v2`)

این سند وضعیت واقعی و شفاف کل نقشه راه نسخه ۲ (۵۵ تسک در فازهای ۰ تا ۷) را نشان می‌دهد.

## تکمیل و تأییدشده با تست (۵۱ از ۵۵)
- **فاز ۰ — Foundation & Live Chat (۶/۶):** دیتابیس `0009_model_providers`، API ارائه‌دهنده OpenAI-Compatible، فرم تنظیمات گرافیکی، `AGENT_ADMIN_TOKEN` و چت زنده با مدل واقعی.
- **فاز ۱ — Live Execution & Onboarding (۸/۸):** `TaskWorkerLoop` واقعی، UI زنده ایجنت‌ها و تسک‌ها، Presetها (OpenRouter / Groq / Ollama / LM Studio) و Setup Wizard یک‌بارمصرف.
- **فاز ۲ — Workspaces & File Tools (۸/۸):** دیتابیس `0010_workspaces`، ابزارهای امن فایل ویندوز (`workspace_tools.py`)، صف تأیید با unified diff و بکاپ `.agent.bak`، حلقه چندمرحله‌ای `tool_loop.py` و Audit Log کامل.
- **فاز ۳ — Windows System Control (۶/۶):** پلاگین رسمی `windows-control`، کنترل صدا، صف تأیید انرژی (fail-closed)، لیست سفید برنامه‌ها، دکمه‌های مجوز در پنل و تست‌های Mock.
- **فاز ۴ — Desktop & Media Automation (۶/۶):** پردازش دسته‌ای امن Pillow (بدون بازنویسی فایل اصلی)، تولید اسکریپت ExtendScript (`.jsx`) فتوشاپ و پنل گرافیکی.
- **فاز ۵ — Telegram Connector (۷/۷):** کانکتور Bot API با `urllib` استاندارد (بدون وابستگی `httpx`)، ذخیره کلیدها فقط در `SecretStore`، گزارش خلاصه، صف تأیید ارسال، محدودیت نرخ (`429`) و پنل گرافیکی.
- **فاز ۶ — Remote Gateway & Voice (۶/۶):** صدور/لغو فوری توکن دستگاه‌ها (`TokenRegistry.register/revoke`)، لایه STT/TTS فارسی و راهنمای Tailscale/WireGuard/vLLM/Ollama.
- **فاز ۷ — بخش‌های آماده روی دیسک (۴/۸):**
  - راه‌انداز یک‌کلیکی ویندوز (`Agent.bat`)
  - پروژه اسکلت Flutter اندروید (`mobile/agent_android/`)
  - کلاینت API دارت (`lib/services/agent_api.dart`)
  - رابط RTL فارسی (ایجنت‌ها، چت، تأییدها، اتصال امن)

## موارد نیازمند SDK بومی اندروید (۴ از ۵۵ — هنوز پیاده‌سازی بومی یا بیلد نشده)
- `v2-p7-sms-call`: پیاده‌سازی MethodChannel بومی Kotlin برای `SEND_SMS` و `CALL_PHONE` با دیالوگ تأیید.
- `v2-p7-notif-ctrl`: پیاده‌سازی `NotificationListenerService`، آلارم و کنترل صدای گوشی در Android.
- `v2-p7-accessibility`: پیاده‌سازی `AgentAccessibilityService` با لیست مستثنی اپ‌های بانکی و امنیتی.
- `v2-p7-apk-release`: نصب `Flutter SDK` و `Android SDK` روی سیستم و بیلد واقعی `app-release.apk`.

## وابستگی‌های اختیاری زمان اجرا
- `Pillow`: برای پردازش واقعی عکس در فاز ۰۴ (تست واحد آن تا نصب `Pillow` اسکیپ می‌شود).
- `pycaw`: برای تنظیم واقعی درصد صدای ویندوز.
- `telethon`: فقط در صورت نیاز به اتصال اکانت شخصی تلگرام (MTProto).
- `faster-whisper` / `edge-tts` یا `pyttsx3`: برای اجرای لوکال STT/TTS فارسی.
