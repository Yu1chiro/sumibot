# Sumi Bot (Gemini) — natural, ringan untuk 512MB RAM
Jalankan: `pip install -r requirements.txt` lalu `python main.py` (isi `.env` dulu, lihat `.env.example`).
Aktifkan **Message Content Intent** di Developer Portal.

## Member (tanpa command)
- `sumi lu apa kabar` — dijawab tanpa tag
- `sumi temenin si @mira11 [30 menit]` — auto-balas mira beberapa menit; `sumi stop` untuk berhenti
- `sumi panggil @mira` — Sumi nge-tag mira
- `sumi ingat aku suka kopi` / `sumi lupain` — catatan pribadi
- Di channel `ai-chat` / `general` Sumi nimbrung sendiri (sesekali me-reply)

## Sesi ngobrol
Setelah nama Sumi disebut sekali, Sumi lanjut membalas orang itu tanpa perlu dipanggil lagi (default 5 menit sejak balasan terakhir, env `SESSION_MINUTES`). `sumi stop` mengakhiri sesi.
Di channel `ai-chat`/`general`, Sumi juga ikut menanggapi obrolan antar-member sesuai konteks (peluang lebih tinggi untuk pertanyaan / banyak orang aktif; Gemini boleh diam).

## Owner/admin: `/sumi aktif | nonaktif | status | role | role_tambah | model | apikey`
Env opsional: `NIMBRUNG_PCT` (default 30), `OWNER_IDS`, `MODEL`.
