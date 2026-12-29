# Agent v2 — اپلیکیشن اندروید (Flutter)

این پوشه اسکلت آماده و قابل توسعه اپلیکیشن اندروید `Agent v2` است که مستقیماً به همان هسته مرکزی و API امن روی ویندوز متصل می‌شود.

## پیش‌نیازهای ساخت APK روی ویندوز
در حال حاضر ابزارهای `flutter`، `java` و `Android SDK` روی سیستم نصب نیستند. پس از نصب:
1. نصب **Flutter SDK** و اجرای `flutter doctor`.
2. در این پوشه دستور زیر را اجرا کنید:
   ```powershell
   cd C:\Projects\Agent\mobile\agent_android
   flutter pub get
   flutter build apk --release
   ```
3. فایل خروجی در `build\app\outputs\flutter-apk\app-release.apk` ساخته می‌شود.

## نکات امنیتی مهم
- همیشه از **توکن مجزای دستگاه (`agdev_...`)** صادرشده از `POST /api/v1/gateway/devices` استفاده کنید (نه توکن اصلی ادمین).
- اتصال از خارج از خانه فقط از طریق **Tailscale / WireGuard / HTTPS Reverse Proxy** انجام شود.
- مجوزهای `SEND_SMS` و `CALL_PHONE` برای نسخه APK مستقیم در `AndroidManifest.xml` به‌صورت کامنت‌شده قرار گرفته‌اند و فقط پس از پیاده‌سازی تأیید صریح کاربر باید فعال شوند.
- در سرویس `AccessibilityService` همیشه اپ‌های بانکی، رمزنگاری و احراز هویت باید مستثنی بمانند.
