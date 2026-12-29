# CensorMe! v3 — Media Composer

Telegram bot untuk menyusun media sebelum dipublikasikan ulang. Menggunakan native Telegram Spoiler, inline keyboard, dan SQLite.

## Fitur
- Dashboard inline keyboard pribadi per pengguna.
- Tambahkan foto, video, dan GIF/animation ke draft.
- Rearrange urutan media dengan tombol naik/turun.
- Toggle native spoiler per media (ON/OFF).
- Hapus satu item atau kosongkan seluruh draft.
- Publish draft dengan satu tombol.
- Foto dan video dapat dicampur dalam satu Telegram media-group bubble.
- GIF/animation dikirim sebagai pesan tersendiri karena Telegram Bot API tidak mendukung GIF sebagai item album foto/video.
- Draft tersimpan di SQLite dan bertahan setelah restart.
- Maksimal 10 item draft secara default.

## Cara menggunakan
1. Jalankan bot dan tekan `/start`.
2. Kirim foto, video, atau GIF ke chat.
3. Dashboard akan diperbarui dan menampilkan seluruh item draft.
4. Pada baris tiap item:
   - `🫣 ON / 👁 OFF`: toggle spoiler item tersebut.
   - `⬆️ / ⬇️`: ubah urutan.
   - `✖️`: hapus item.
5. Tekan `📤 SEND ALBUM` untuk menerbitkan draft.
6. Gunakan `🗑 CLEAR ALL` untuk mengosongkan draft.
7. `/new` membuat draft kosong baru.

## Catatan perilaku Telegram
- Bot tidak mengubah pesan asli pengguna menjadi spoiler. Bot mengirim salinan baru.
- Setiap item foto/video di album dapat memiliki pengaturan spoiler sendiri melalui `has_spoiler`.
- Telegram media group mendukung foto/video, termasuk campuran foto dan video.
- GIF/animation tidak dapat menjadi item media group; bot mengirimnya terpisah sesuai urutan draft.
- Caption teks diteruskan, tetapi formatting entities khusus pada caption tidak disimpan di database pada versi ini.
- Dashboard dan draft terikat pada chat + user. Di grup, setiap pengguna memiliki draft terpisah.
- Untuk membaca seluruh media grup, sesuaikan Group Privacy Mode melalui BotFather. Bot memerlukan izin mengirim media.
- `DELETE_ORIGINAL=true` akan mencoba menghapus pesan sumber setelah disimpan ke draft. Di grup, bot perlu izin delete messages. Default `false`.

## Instalasi lokal
Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Salin `.env.example` menjadi `.env`, isi token, lalu:
```bash
python bot.py
```

## Deploy Railway
1. Upload folder ini ke repository GitHub.
2. Hubungkan repository di Railway.
3. Tambahkan environment variables dari `.env.example`.
4. Jalankan sebagai service/worker dengan command `python bot.py`.
5. Pasang persistent volume dan arahkan `DATABASE_PATH` ke volume tersebut agar draft SQLite tetap tersimpan saat redeploy/restart.

Bot menggunakan long polling; domain dan webhook tidak diperlukan.

## Environment variables
| Variable | Default | Fungsi |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | wajib | Token BotFather |
| `DATABASE_PATH` | `censorme.sqlite3` | Lokasi SQLite |
| `MAX_DRAFT_ITEMS` | `10` | Batas item per draft (1–10) |
| `DELETE_ORIGINAL` | `false` | Hapus pesan sumber setelah disimpan |
| `LOG_LEVEL` | `INFO` | Logging |

## Keamanan
Jangan commit `.env`, token bot, atau database berisi file IDs ke GitHub. Jika token terpublikasi, reset melalui BotFather.

## Lisensi
MIT.
