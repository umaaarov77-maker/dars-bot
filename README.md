# DarsBot — Dasturlash Tillari & Startap Loyihalar (Telegram Bot + Mini App)

## Imkoniyatlar
- **6 ta to'liq darslik (O'zbekcha):** C (34 dars), Python (31 dars), HTML (25 dars), CSS (25 dars), JavaScript (25 dars), Dart (20 dars) — jami 160 dars.
- **Kunlik SMS xabarlar (Asia/Tashkent):**
  - **11:00** — Kunlik o'qish eslatmasi.
  - **00:00** — Bugun o'rganilgan mavzular bo'yicha hisobot (`/organish` yoki Mini App orqali).
- **Ruxsat va To'lov Tizimi:**
  - `ADMIN_IDS`, `ALLOWED_IDS`, `ALLOWED_USERNAMES`dagilar bepul kiradi (`/adduser` ham bor).
  - Boshqa odamlar kirsa **Telegram Stars (`XTR`)** yoki **Karta / Click cheki** orqali to'lov qilib avtomatik/admin tasdig'i bilan kiradi.

## VS Code da ishga tushirish
1. Papkani VS Code da oching (`File -> Open Folder` / `Файл -> Открыть папку`).
2. Terminalda kutubxonalarni o'rnating:
   ```bash
   pip install -r requirements.txt
   ```
3. `.env.example` dan `.env` yarating va token, admin ID, karta raqamini kiriting.
4. Botni ishga tushiring:
   ```bash
   python bot.py
   ```
