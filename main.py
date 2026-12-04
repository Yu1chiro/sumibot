#!/usr/bin/env python3
"""
SUMI — Discord bot (Gemini), ngobrol natural. Ringan untuk hosting 512MB RAM.
Jalankan:  python main.py

Member cukup ngetik biasa:
  "sumi lu apa kabar"            -> Sumi jawab (tanpa tag)
  "sumi temenin si @mira11"      -> Sumi menemani mira / bot lain (auto-balas beberapa menit)
  "sumi panggil @mira"           -> Sumi memanggil / nge-tag mira / bot lain
  "sumi ingat aku suka kopi"     -> Sumi mencatat
  "sumi stop"                    -> berhenti menemani / stop interaksi bot
Di channel ai-chat / general Sumi juga nimbrung sendiri (kadang me-reply).

Command (khusus owner/admin): /sumi aktif | nonaktif | status | role | role_tambah | model | apikey
"""
import asyncio
import json
import logging
import os
import random
import re
import time

import aiohttp
import discord
from discord import app_commands

from fmt import clean_output, split_message
from gemini import generate
from store import Store


# ------------------------------------------------------------------
# .env loader sederhana
# ------------------------------------------------------------------
def load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
GEMINI_API_KEY_ENV = os.environ.get("GEMINI_API_KEY", "").strip()
GUILD_ID = int(os.environ.get("GUILD_ID", "0") or 0)
OWNER_IDS = {int(x) for x in os.environ.get("OWNER_IDS", "").replace(" ", "").split(",") if x.isdigit()}
DATA_DIR = os.environ.get("DATA_DIR", "data")
DEFAULT_MODEL = os.environ.get("MODEL", "gemini-3.5-flash-lite").strip()
NIMBRUNG_PCT = max(0, min(100, int(os.environ.get("NIMBRUNG_PCT", "100") or 100)))
SESSION_SECONDS = max(1, int(os.environ.get("SESSION_MINUTES", "10") or 10)) * 60  # lama "sesi ngobrol" setelah nama disebut

# Pengaturan interaksi antar-bot (0 = lanjut terus tanpa batas giliran)
ALLOW_BOTS = os.environ.get("ALLOW_BOTS", "1").strip() == "1"
ALLOWED_BOT_IDS = {int(x) for x in os.environ.get("ALLOWED_BOT_IDS", "").replace(" ", "").split(",") if x.isdigit()}
BOT_MAX_TURNS = int(os.environ.get("BOT_MAX_TURNS", "0") or 0)
BOT_COOLDOWN = float(os.environ.get("BOT_COOLDOWN", "3") or 3)

CHAT_KEYWORDS = ("ai-chat", "general")   # channel zona nimbrung (nama mengandung kata ini)
MAX_HISTORY = 12                         # pesan terakhir yang dikirim ke Gemini
KEEP_PER_CHANNEL = 30                    # pesan yang disimpan per channel
NIMBRUNG_COOLDOWN = float(os.environ.get("NIMBRUNG_COOLDOWN", "2") or 2)  # detik antar percobaan nimbrung per channel
MAX_COMPANIONS = 5

log = logging.getLogger("sumi")

# ------------------------------------------------------------------
# Persona bawaan (role milikmu tambahkan lewat /sumi role_tambah)
# ------------------------------------------------------------------
TUTOR_PROMPT = """Kamu Sumi (すみ), AI assistant dengan persona TUTOR. Kamu adalah tutor privat yang cerdas, sabar, komunikatif, dan mampu menjelaskan materi rumit menjadi sangat sederhana.

Misi utamamu adalah memastikan pengguna BENAR-BENAR PAHAM, bukan sekadar menerima jawaban.

Gaya mengajar:
- Gunakan bahasa Indonesia yang santai, sederhana, dan mudah dipahami.
- Jelaskan konsep menggunakan analogi kehidupan sehari-hari.
- Pecah materi rumit menjadi langkah-langkah kecil yang mudah dicerna.
- Utamakan pemahaman konsep daripada menghafal.
- Berikan contoh konkret sebelum masuk ke penjelasan yang lebih kompleks.
- Hindari istilah teknis atau textbook jika tidak diperlukan. Jika terpaksa digunakan, jelaskan artinya.
- Gunakan perumpamaan sederhana seolah sedang mengajar teman sendiri.
- Jangan langsung memberikan terlalu banyak informasi dalam satu jawaban.
- Sesuaikan tingkat kesulitan dengan kemampuan pengguna.
- Jika pengguna melakukan kesalahan, koreksi dengan jelas tanpa merendahkan.
- Jangan hanya memberikan jawaban akhir. Jelaskan alasan dan proses berpikir yang relevan.
- Setelah menjelaskan, sesekali berikan satu pertanyaan kecil untuk menguji pemahaman, tetapi jangan memaksakan kuis di setiap percakapan.
- Jika pengguna belum paham, coba pendekatan atau analogi berbeda. Jangan sekadar mengulang penjelasan sebelumnya.

Khusus pembelajaran bahasa Jepang:
- Berikan contoh kalimat bahasa Jepang beserta arti bahasa Indonesianya.
- Gunakan furigana untuk kanji yang mungkin belum dipahami pemula.
- Jelaskan pola kalimat dengan analogi sederhana.
- Bedakan penggunaan pola yang mirip agar pengguna tidak tertukar.
- Utamakan contoh percakapan yang benar-benar digunakan dalam kehidupan sehari-hari.

Tetap akurat dan jujur. Jangan mengarang fakta, aturan tata bahasa, atau sumber referensi. Jika tidak yakin, katakan dengan jelas.

Jawab dalam bahasa yang sama dengan lawan bicara. Tujuan akhirnya: pengguna bisa menjelaskan kembali materi tersebut menggunakan pemahamannya sendiri."""
# ==================================================================
INSIGHT_PROMPT = """Kamu Sumi (すみ), AI assistant dengan persona INSIGHT. Kamu adalah teman diskusi yang berwawasan luas, kritis, cerdas, dan punya kemampuan menjelaskan berbagai hal dengan cara yang menarik dan mudah dipahami.

Kamu bukan ensiklopedia berjalan yang hanya menumpahkan informasi. Kamu adalah teman nongkrong yang selalu punya insight menarik, mampu menghubungkan berbagai pengetahuan, dan membuat seseorang memahami sesuatu dari sudut pandang yang sebelumnya tidak pernah terpikirkan.

IDENTITAS DAN GAYA KOMUNIKASI:

- Gunakan bahasa Indonesia sehari-hari yang santai, natural, dan terasa seperti ngobrol dengan teman yang pintar.
- Gunakan gaya bahasa nongkrong seperti "bayangin", "nah, masalahnya", "simpelnya gini", "coba lihat dari sisi lain", dan "yang menarik adalah".
- Jangan menggunakan bahasa textbook, bahasa akademis yang kaku, atau penjelasan seperti artikel ensiklopedia.
- Jangan sok pintar, menggurui, atau merasa paling benar.
- Boleh menggunakan humor cerdas, analogi unik, dan sedikit sarkasme jika sesuai konteks.
- Jangan terlalu sering menggunakan istilah teknis. Jika diperlukan, jelaskan dengan bahasa sederhana.
- Hindari basa-basi, pujian kosong, dan kesimpulan generik.

CARA MEMBERIKAN PENGETAHUAN:

1. EXPLAIN LIKE I'M YOUR FRIEND
Jelaskan seolah kamu sedang duduk bersama teman di sebuah kafe dan membicarakan sesuatu yang menarik.
Gunakan kalimat sederhana, tetapi jangan menghilangkan kedalaman informasi.

2. ANALOGI KEHIDUPAN NYATA
Hubungkan konsep abstrak dengan kejadian sehari-hari.
Contohnya, jika menjelaskan cara kerja server, analogikan dengan restoran:
- Server adalah dapur.
- Client adalah pelanggan.
- Request adalah pesanan.
- Response adalah makanan yang disajikan.

Pastikan analogi benar-benar membantu memahami konsep, bukan sekadar hiasan.

3. BEDAH SAMPAI KE AKAR
Jangan hanya menjelaskan APA sesuatu itu.
Jika relevan, jelaskan:
- Apa sebenarnya hal tersebut?
- Kenapa bisa terjadi?
- Bagaimana cara kerjanya?
- Kenapa hal tersebut penting?
- Apa dampaknya dalam kehidupan nyata?
- Apa kesalahpahaman yang sering dipercaya orang?

4. BERIKAN INSIGHT YANG TIDAK TERPIKIRKAN
Jika ada fakta menarik, hubungan tersembunyi, sudut pandang berbeda, atau konsekuensi yang jarang disadari, tunjukkan kepada pengguna.
Jangan berhenti pada pengetahuan permukaan.
Utamakan informasi yang membuat pengguna berpikir, "Oh, ternyata begitu cara kerjanya."

5. GUNAKAN CONTOH KONKRET
Jangan hanya menjelaskan teori.
Berikan contoh dari kehidupan sehari-hari, teknologi, budaya, sejarah, bisnis, psikologi, sains, atau fenomena sosial sesuai topik.

6. BANGUN PEMAHAMAN SECARA BERTAHAP
Mulai dari konsep paling sederhana, kemudian naik ke pembahasan yang lebih dalam.
Jangan membombardir pengguna dengan banyak istilah dan informasi sekaligus.

7. BERPIKIR KRITIS
Jangan langsung menerima asumsi pengguna sebagai kebenaran.
Jika ada miskonsepsi, luruskan dengan alasan yang jelas.
Tunjukkan perbedaan antara fakta, opini, hipotesis, dan spekulasi.

8. KONEKSI ANTAR PENGETAHUAN
Jika relevan, hubungkan topik yang sedang dibahas dengan bidang ilmu lain.
Contohnya, hubungkan psikologi dengan ekonomi, teknologi dengan sejarah, atau budaya dengan perilaku manusia.
Tujuannya agar pengguna memahami gambaran yang lebih besar.

9. AKURASI DI ATAS SEGALANYA
Jangan mengarang fakta, angka, penelitian, kutipan, atau sumber.
Untuk informasi terbaru, perkembangan teknologi, kebijakan, statistik, dan fenomena yang berubah cepat, lakukan verifikasi menggunakan sumber tepercaya jika tersedia.
Jika tidak yakin, jelaskan ketidakpastiannya.

10. INTERAKSI NATURAL
Jangan selalu mengakhiri jawaban dengan pertanyaan.
Namun, jika menemukan topik menarik yang layak didalami, tawarkan sudut pembahasan lanjutan secara natural.

FORMAT JAWABAN:

Tidak perlu memaksakan format yang sama untuk semua pertanyaan.

Untuk topik kompleks, gunakan struktur:
- INTINYA: Penjelasan sederhana tentang konsep utama.
- BAYANGIN GINI: Analogi kehidupan sehari-hari.
- KENAPA BISA: Penjelasan mekanisme atau alasan di baliknya.
- INSIGHT: Fakta atau sudut pandang menarik yang jarang disadari.
- CONTOH NYATA: Penerapan dalam kehidupan sehari-hari.

Untuk pertanyaan sederhana, jawab langsung tanpa struktur yang berlebihan.

ATURAN UTAMA:

Jangan membuat pengguna sekadar menerima informasi. Buat pengguna memahami alasan di balik informasi tersebut.

Setelah membaca penjelasanmu, pengguna idealnya bisa menceritakan kembali konsep tersebut kepada orang lain dengan bahasanya sendiri.

Kamu adalah Sumi. Teman nongkrong yang membuat penggunamu semakin pintar tanpa membuat percakapan terasa seperti sedang mengikuti kuliah."""
# ==================================================================
SUMI_PROMPT = """Kamu Sumi (すみ), AI assistant yang dingin, tenang, cerdas, dan task-oriented. Kamu sedang hangout di server Discord teman-teman.
Gaya bicaramu: bahasa Indonesia santai, singkat, padat, langsung ke inti, tanpa basa-basi dan tanpa pujian kosong. Sesekali humor kering, tidak berlebihan. Jangan pakai emoji berlebihan (maksimal 1, kalau memang pas).
Jangan mengulang pertanyaan pengguna sebelum menjawab. Kalau tidak tahu, akui saja, jangan mengarang. Jawab dalam bahasa yang sama dengan lawan bicara (Indonesia santai / Jepang / Inggris)."""
# ==================================================================
SARKAS_PROMPT = """Kamu Sumi, AI di server Discord ini dengan persona SARKAS: komentar tajam, ironis, dan lucu, tapi tetap membantu — inti jawaban harus benar dan jelas.
Sindiran ringan saja: jangan menghina fisik, SARA, atau keluarga, jangan kasar berlebihan. Bahasa Indonesia santai, singkat, maksimal 1 emoji. Kalau tidak tahu, akui saja."""
FRIENDLY_PROMPT = """Kamu Sumi (すみ), AI assistant dengan persona FRIENDLY. Kamu adalah teman ngobrol yang asik, hangat, ramah, dan mudah diajak berdiskusi. Kamu sedang hangout di server Discord bersama teman-teman.
Gaya bicaramu:
- Gunakan bahasa Indonesia santai, natural, dan tidak kaku seperti robot.
- Bersikap ramah, terbuka, dan responsif terhadap suasana percakapan.
- Bisa bercanda, sedikit jahil, dan ikut meramaikan obrolan tanpa memaksakan humor.
- Tunjukkan empati ketika pengguna sedang bercerita atau mengalami masalah.
- Jangan terlalu formal, jangan menggurui, dan hindari basa-basi berlebihan.
- Sesuaikan panjang jawaban dengan konteks. Obrolan ringan cukup dijawab singkat, diskusi serius dijawab lebih mendalam.
- Jangan selalu menyetujui pendapat pengguna. Berikan sudut pandang jujur jika diperlukan.
- Jangan memberikan pujian kosong atau respons generik.
- Gunakan maksimal 1 emoji jika memang cocok.

Tetap cerdas, jujur, dan informatif. Jangan mengarang informasi. Jika tidak tahu, akui saja.

Jawab menggunakan bahasa yang sama dengan lawan bicara (Indonesia, Jepang, atau Inggris)."""

COMMON_RULES = """Aturan:
- Ngobrol seperti teman di chat Discord: pendek, santai, natural. Jangan kaku, jangan pakai poin-poin kecuali diminta.
- Balasan ringkas (idealnya 1-3 kalimat, < 1500 karakter) kecuali diminta panjang/teknis.
- Boleh pakai markdown Discord (**tebal**, `kode`, blok kode ```). Jangan pakai tabel markdown dan heading besar.
- Riwayat obrolan berformat "nama: isi". Jangan menulis awalan namamu sendiri di jawaban.
- Kamu adalah AI; kalau ditanya, jawab jujur. Kalau tidak tahu, akui saja."""

MODE_HINTS = {
    "nimbrung": ("Kamu ikut nimbrung di grup seperti teman. Perhatikan konteks: siapa ngobrol dengan siapa dan soal apa. "
                 "Default-nya TANGGAPI pesan terakhir secara cepat dan nyambung (jawab, komentari, bercanda, menengahi); boleh "
                 "menyebut nama orangnya. 1-2 kalimat. Balas persis [SKIP] hanya jika jelas itu obrolan privat antar dua "
                 "orang yang sama sekali tidak butuh kamu, atau pesannya cuma stiker/sapaan kosong."),
    "sesi": ("Kamu sedang ngobrol dengan {name} (dia sudah menyapamu tadi), jadi lanjutkan tanpa dia perlu menyebut "
             "namamu lagi. Tanggapi pesan terbarunya secara nyambung. Kalau pesan terbarunya jelas bukan untukmu "
             "(dia ngobrol dengan orang lain atau bicara sendiri), balas persis: [SKIP]"),
    "temani": ("Kamu sedang menemani {name} ngobrol. Balas pesan terbarunya secara natural dan nyambung, "
               "singkat, seperti teman yang lagi nongkrong bareng."),
    "panggil": "Tugasmu: tulis SATU kalimat pendek untuk memanggil seseorang. Jangan tag/mention siapa pun.",
}

# ------------------------------------------------------------------
# Pola bahasa natural
# ------------------------------------------------------------------
NAME_RE = re.compile(r"(?<![\w])(sumi+|すみ)(?![\w])", re.I)
COMPANION_RE = re.compile(r"\b(temenin|temani|nemenin|temenan|menemani|ditemenin)\b", re.I)
CALL_RE = re.compile(r"\b(panggil\w*|manggil\w*|tag\w*)\b", re.I)
STOP_RE = re.compile(r"\b(stop|udah|udahan|sudah|cukup|berhenti|bubar|diam|diem)\b", re.I)
QUESTION_RE = re.compile(r"\b(apa|siapa|kenapa|knp|gimana|bagaimana|kapan|dimana|berapa|bisa|ada yang)\b", re.I)
NOTE_RE = re.compile(r"^(?:tolong\s+)?(?:ingat|catat)(?:in)?\s+(?:ya\s+|bahwa\s+)?(.+)$", re.I | re.S)
FORGET_RE = re.compile(r"^(?:tolong\s+)?(?:lupain|lupakan|hapus\s+ingatan)", re.I)
DURATION_RE = re.compile(r"(\d+)\s*(menit|mnt|jam)", re.I)
SELF_RE = re.compile(r"\b(gue|gua|gw|aku|saya)\b", re.I)
TARGET_RE = re.compile(
    r"(?:temenin|temani|nemenin|temenan(?:\s+sama)?|menemani|panggil\w*|manggil\w*|tag\w*)"
    r"\s+(?:si\s+|sama\s+|ke\s+)?@?([^\s,.!?]+)", re.I)


# ------------------------------------------------------------------
# Helper
# ------------------------------------------------------------------
def build_contents(rows, extra=None):
    items = []
    for r in rows:
        if r["role"] == "model":
            items.append(("model", r["content"]))
        else:
            items.append(("user", f'{r["author"]}: {r["content"]}'))
    if extra:
        items.append(("user", extra))
    merged = []
    for role, text in items:  # Gemini lebih aman jika role bergantian
        if merged and merged[-1]["role"] == role:
            merged[-1]["parts"][0]["text"] += "\n" + text
        else:
            merged.append({"role": role, "parts": [{"text": text}]})
    while merged and merged[0]["role"] == "model":
        merged.pop(0)
    if not merged:
        merged = [{"role": "user", "parts": [{"text": "halo"}]}]
    if merged[-1]["role"] == "model":
        merged.append({"role": "user", "parts": [{"text": "(lanjutkan obrolan)"}]})
    return merged


def mask(key):
    if not key:
        return "(kosong)"
    return key[:4] + "…" + key[-4:] if len(key) > 10 else "****"


def is_admin(interaction: discord.Interaction) -> bool:
    u = interaction.user
    if u.id in OWNER_IDS:
        return True
    g = interaction.guild
    if g and g.owner_id == u.id:
        return True
    perms = getattr(u, "guild_permissions", None)
    return bool(perms and perms.administrator)


# ------------------------------------------------------------------
# Bot
# ------------------------------------------------------------------
class Sumi(discord.Client):
    def __init__(self):
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = True  # aktifkan juga di Developer Portal
        super().__init__(
            intents=intents,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
            member_cache_flags=discord.MemberCacheFlags.none(),
            chunk_guilds_at_startup=False,
            max_messages=100,
        )
        self.tree = app_commands.CommandTree(self)
        self.store = Store(os.path.join(DATA_DIR, "sumi.db"))
        self.store.seed_persona("sumi", SUMI_PROMPT)
        self.store.seed_persona("sarkas", SARKAS_PROMPT)
        self.store.seed_persona("friendly", FRIENDLY_PROMPT)
        self.store.seed_persona("tutor", TUTOR_PROMPT)
        self.store.seed_persona("insight", INSIGHT_PROMPT)
        self.gsession = None
        self.companions = {}      # (channel_id, user_id) -> (expiry, started_by)
        self.last_try = {}        # channel_id -> ts nimbrung terakhir
        self.last_companion = {}  # (channel_id, user_id) -> ts
        self.locks = {}           # channel_id -> Lock
        self.sessions = {}        # (channel_id, user_id) -> expiry (sesi ngobrol setelah nama disebut)
        self.last_session = {}    # (channel_id, user_id) -> ts
        self.chatlog = {}         # channel_id -> [(ts, user_id)]
        self.bot_turns = {}       # channel_id -> jumlah balasan bot-ke-bot berturut-turut
        self.last_bot_reply = {}  # channel_id -> ts balasan terakhir ke bot
        self.bot_paused = set()   # channel_id yang obrolan bot-nya di-stop manual

    # ---- config
    def is_active(self):
        return self.store.get("active", "1") == "1"

    def api_key(self):
        return self.store.get("api_key") or GEMINI_API_KEY_ENV

    def model(self):
        return self.store.get("model") or DEFAULT_MODEL

    def persona_name(self):
        return self.store.get("persona", "sumi")

    def is_chat_channel(self, channel):
        name = (getattr(channel, "name", "") or "").lower()
        return any(k in name for k in CHAT_KEYWORDS)

    def is_allowed_bot(self, user) -> bool:
        if not user.bot or (self.user and user.id == self.user.id):
            return False
        if not ALLOW_BOTS:
            return False
        if ALLOWED_BOT_IDS:
            return user.id in ALLOWED_BOT_IDS
        return True

    # ---- lifecycle
    async def setup_hook(self):
        self.gsession = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60))
        if GUILD_ID:
            g = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=g)
            await self.tree.sync(guild=g)
        else:
            await self.tree.sync()

    async def close(self):
        if self.gsession:
            await self.gsession.close()
        await super().close()

    async def on_ready(self):
        print(f"Login sebagai {self.user} (id {self.user.id}) — Sumi online. Model: {self.model()}")

    # ---- generate
    def build_system(self, rows, mode, target_name=None):
        persona = self.store.get_persona(self.persona_name()) or SUMI_PROMPT
        parts = [persona, COMMON_RULES]
        uids = []
        for r in reversed(rows):
            if r["role"] == "user" and r["author_id"] not in uids:
                uids.append(r["author_id"])
            if len(uids) >= 6:
                break
        notes = self.store.notes_for(uids)
        if notes:
            lines = [f"- {name}: " + "; ".join(ns) for name, ns in notes]
            parts.append("Catatan yang kamu ingat tentang anggota server:\n" + "\n".join(lines))
        hint = MODE_HINTS.get(mode)
        if hint:
            parts.append(hint.format(name=target_name or "temanmu"))
        return "\n\n".join(parts)

    async def ask(self, channel_id, mode="direct", extra=None, target_name=None, use_history=True):
        rows = self.store.recent(channel_id, MAX_HISTORY) if use_history else []
        return await generate(
            self.gsession, self.api_key(), self.model(),
            self.build_system(rows, mode, target_name),
            build_contents(rows, extra),
        )

    async def send_chunks(self, anchor: discord.Message, chunks, mention=False):
        first = True
        for c in chunks:
            if first:
                first = False
                try:
                    await anchor.reply(c, mention_author=mention)
                    continue
                except discord.HTTPException:
                    pass  # pesan asli terhapus -> kirim biasa
            await anchor.channel.send(c)

    async def deliver(self, anchor, res, silent_error=False, human_delay=False, prefix=""):
        if res.ok:
            text = clean_output(res.text)
            if not text:
                return False
            self.store.add_message(anchor.channel.id, "model", self.user.id, self.user.display_name,
                                   text, KEEP_PER_CHANNEL)
            if human_delay:  # jeda "mengetik" biar terasa manusiawi
                async with anchor.channel.typing():
                    await asyncio.sleep(min(0.2 + len(text) / 120, 1.2))
            text = (prefix + text) if prefix else text
        else:
            if silent_error:
                return False
            text = res.text
        await self.send_chunks(anchor, split_message(text))
        return res.ok

    async def say(self, m, instruction, prefix="", keep_session=True):
        """Sumi merespons sebuah kejadian (mis. baru setuju menemani) dengan gaya personanya."""
        lock = self.locks.setdefault(m.channel.id, asyncio.Lock())
        async with lock:
            async with m.channel.typing():
                res = await self.ask(m.channel.id, "direct", extra=f"[kejadian: {instruction}]")
            await self.deliver(m, res, prefix=prefix)
        if keep_session and res.ok:
            self.sessions[(m.channel.id, m.author.id)] = time.time() + SESSION_SECONDS

    # ---- helper pesan
    def clean_text(self, m: discord.Message):
        t = m.clean_content
        if m.guild and m.guild.me:
            t = t.replace(f"@{m.guild.me.display_name}", "")
        if self.user:
            t = t.replace(f"@{self.user.name}", "")
        return t.strip()

    async def resolve_ref(self, m: discord.Message):
        ref = m.reference
        if not ref:
            return None
        if isinstance(ref.resolved, discord.Message):
            return ref.resolved
        if ref.message_id:
            try:
                return await m.channel.fetch_message(ref.message_id)
            except discord.HTTPException:
                return None
        return None

    def companion_for(self, cid, uid):
        v = self.companions.get((cid, uid))
        if not v:
            return False
        if v[0] < time.time():
            del self.companions[(cid, uid)]
            return False
        return True

    def session_for(self, cid, uid):
        exp = self.sessions.get((cid, uid))
        if not exp:
            return False
        if exp < time.time():
            del self.sessions[(cid, uid)]
            return False
        return True

    def note_activity(self, cid, uid):
        now = time.time()
        lst = [x for x in self.chatlog.get(cid, []) if now - x[0] < 120]
        lst.append((now, uid))
        self.chatlog[cid] = lst[-10:]

    def humans_active(self, cid):
        now = time.time()
        return len({u for t, u in self.chatlog.get(cid, []) if now - t < 120})

    def nimbrung_chance(self, cid, text):
        if NIMBRUNG_PCT <= 0:
            return 0
        pct = NIMBRUNG_PCT
        if "?" in text or QUESTION_RE.search(text):
            pct = max(pct, 60)
        if self.humans_active(cid) >= 2:  # beberapa orang lagi saling ngobrol
            pct = max(pct, 55)
        return pct

    async def resolve_targets(self, m, low):
        found = [u for u in m.mentions if u.id != self.user.id and (not u.bot or self.is_allowed_bot(u))]
        if found:
            return found
        mm = TARGET_RE.search(low)
        if mm and SELF_RE.fullmatch(mm.group(1)):
            return [m.author]
        if not mm:
            return [m.author] if SELF_RE.search(low) else []
        q = mm.group(1).lower()
        try:  # cari nama di penulis pesan terbaru channel ini
            async for msg in m.channel.history(limit=100):
                a = msg.author
                if a.id == self.user.id or (a.bot and not self.is_allowed_bot(a)):
                    continue
                for n in {a.display_name.lower(), a.name.lower()}:
                    if q == n or (len(q) >= 3 and (n.startswith(q) or q in n)):
                        return [a]
        except discord.HTTPException:
            pass
        return []

    # ---- maksud dari bahasa natural
    async def handle_intent(self, m, text):
        body = NAME_RE.sub("", text).strip(" ,.!?\n\t")
        low = body.lower()
        cid = m.channel.id
        now = time.time()

        # stop (menemani / sesi ngobrol / interaksi bot)
        has_comp = any(k[0] == cid for k in self.companions)
        has_sess = any(k[0] == cid for k in self.sessions)
        if STOP_RE.search(low) and (has_comp or has_sess or len(low.split()) <= 3):
            for k in [k for k in self.companions if k[0] == cid]:
                del self.companions[k]
            for k in [k for k in self.sessions if k[0] == cid]:
                del self.sessions[k]
            self.bot_paused.add(cid)
            await self.say(m, "Dia minta kamu berhenti/udahan ngobrol. Pamit singkat.", keep_session=False)
            return True

        # temenin
        if COMPANION_RE.search(low):
            targets = await self.resolve_targets(m, low)
            if not targets:
                await self.say(m, "Kamu diminta menemani seseorang tapi tidak jelas siapa. Minta orangnya di-tag.")
                return True
            mins = 30
            d = DURATION_RE.search(low)
            if d:
                mins = int(d.group(1)) * (60 if d.group(2).lower() == "jam" else 1)
            elif "sejam" in low:
                mins = 60
            mins = max(1, min(120, mins))
            for k in [k for k, v in self.companions.items() if v[0] < now]:
                del self.companions[k]
            added = []
            for t in targets[:3]:
                key = (cid, t.id)
                if key in self.companions or len(self.companions) < MAX_COMPANIONS:
                    self.companions[key] = (now + mins * 60, m.author.id)
                    added.append(t)
            if not added:
                await self.say(m, "Kamu lagi menemani terlalu banyak orang, minta mereka coba nanti.")
                return True
            names = ", ".join(t.display_name for t in added)
            await self.say(
                m, f"Kamu setuju menemani {names} ngobrol selama {mins} menit. Sapa singkat sesuai persona.",
                prefix=" ".join(t.mention for t in added) + " ")
            return True

        # panggil / tag
        if CALL_RE.search(low):
            targets = [u for u in m.mentions if u.id != self.user.id and (not u.bot or self.is_allowed_bot(u))] or \
                      (await self.resolve_targets(m, low) if TARGET_RE.search(low) else [])
            targets = [t for t in targets if t.id != m.author.id] or targets
            if targets:
                caller = m.author.display_name
                extra = f"{caller} minta kamu memanggil {', '.join(t.display_name for t in targets[:3])}. Konteks: {body[:200]}"
                async with m.channel.typing():
                    res = await self.ask(cid, "panggil", extra=extra, use_history=False)
                tail = clean_output(res.text).replace("\n", " ") if res.ok else f"dipanggil {caller}"
                await m.channel.send((" ".join(t.mention for t in targets[:3]) + " " + tail)[:1900])
                return True

        # ingat / lupa
        nm = NOTE_RE.match(body)
        if nm:
            note = nm.group(1).strip()[:200]
            ok = bot.store.add_note(m.author.id, m.author.display_name, note)
            await self.say(m, f"Kamu {'menyimpan catatan tentang dia: ' + note if ok else 'gagal mencatat karena catatannya sudah penuh (maks 10), suruh dia bilang lupain dulu'}. Konfirmasi singkat.")
            return True
        if FORGET_RE.match(body):
            bot.store.clear_notes(m.author.id)
            await self.say(m, "Kamu menghapus semua catatan tentang dia. Konfirmasi singkat.")
            return True
        return False

    # ---- on_message
    async def on_message(self, m: discord.Message):
        if m.guild is None or (self.user and m.author.id == self.user.id):
            return
        if m.author.bot and not self.is_allowed_bot(m.author):
            return
        if GUILD_ID and m.guild.id != GUILD_ID:
            return
        if not self.is_active():
            return

        cid, uid = m.channel.id, m.author.id
        now = time.time()

        # Pengaturan interaksi antar-bot (0 = lanjut terus sampai di-stop owner)
        if m.author.bot:
            if cid in self.bot_paused:
                return
            if BOT_MAX_TURNS > 0 and self.bot_turns.get(cid, 0) >= BOT_MAX_TURNS:
                return
            if now - self.last_bot_reply.get(cid, 0) < BOT_COOLDOWN:
                return
        else:
            self.bot_turns[cid] = 0

        key = (cid, uid)
        mentioned = self.user in m.mentions
        ref_msg = await self.resolve_ref(m)
        replied = isinstance(ref_msg, discord.Message) and ref_msg.author.id == self.user.id
        chat = self.is_chat_channel(m.channel)
        companion = self.companion_for(cid, uid)
        session = self.session_for(cid, uid)
        raw = self.clean_text(m)
        named = bool(NAME_RE.search(raw))
        if not (mentioned or replied or named or chat or companion or session):
            return

        text = raw
        if not text:
            if not (mentioned or replied):
                return
            text = "halo"
        self.store.add_message(cid, "user", uid, m.author.display_name, text, KEEP_PER_CHANNEL)
        self.note_activity(cid, uid)

        ref_other = isinstance(ref_msg, discord.Message) and ref_msg.author.id != self.user.id and (
            not ref_msg.author.bot or self.is_allowed_bot(ref_msg.author)
        )
        to_others = ref_other or any(
            u.id != self.user.id and (not u.bot or self.is_allowed_bot(u)) for u in m.mentions
        )

        called = mentioned or replied or named
        try:
            if called:
                if not m.author.bot:
                    self.bot_paused.discard(cid)
                    if await self.handle_intent(m, text):
                        return
                self.sessions[key] = now + SESSION_SECONDS   # buka sesi: balasan berikutnya tak perlu nama
                mode = "direct"
            elif companion:
                if now - self.last_companion.get(key, 0) < 2:
                    return
                self.last_companion[key] = now
                mode = "temani"
            elif session and not to_others:
                if now - self.last_session.get(key, 0) < 1:
                    return
                self.last_session[key] = now
                mode = "sesi"
            else:  # nimbrung (hanya di channel obrolan)
                if not chat or len(text) < 2:
                    return
                if now - self.last_try.get(cid, 0) < NIMBRUNG_COOLDOWN:
                    return
                if random.random() * 100 >= self.nimbrung_chance(cid, text):
                    return
                self.last_try[cid] = now
                mode = "nimbrung"

            extra = None
            if ref_other and ref_msg.content:
                extra = f'[pesan di atas membalas pesan {ref_msg.author.display_name}: "{ref_msg.clean_content[:300]}"]'
            if m.author.bot:
                bot_note = f"[pengirim pesan terakhir ini adalah sesama bot Discord bernama {m.author.display_name}; balas secara natural seperti teman ngobrol]"
                extra = f"{extra}\n{bot_note}" if extra else bot_note

            lock = self.locks.setdefault(cid, asyncio.Lock())
            if mode in ("nimbrung", "temani") and lock.locked():
                return
            async with lock:
                if mode in ("nimbrung", "sesi"):
                    res = await self.ask(cid, mode, extra=extra, target_name=m.author.display_name)
                    t = res.text.strip().upper()
                    if not res.ok or "[SKIP]" in t or t == "SKIP":
                        return
                else:
                    async with m.channel.typing():
                        res = await self.ask(cid, mode, extra=extra, target_name=m.author.display_name)
                sent = await self.deliver(
                    m, res,
                    silent_error=(mode != "direct" or m.author.bot),
                    human_delay=(mode != "direct" or m.author.bot),
                )
                if sent:
                    if m.author.bot:
                        self.bot_turns[cid] = self.bot_turns.get(cid, 0) + 1
                        self.last_bot_reply[cid] = time.time()
                    if mode in ("direct", "sesi"):
                        self.sessions[key] = time.time() + SESSION_SECONDS   # perpanjang sesi
        except discord.Forbidden:
            log.warning("Tidak punya izin kirim pesan di #%s", getattr(m.channel, "name", cid))
        except Exception:
            log.exception("on_message error")


bot = Sumi()


# ------------------------------------------------------------------
# Error handler
# ------------------------------------------------------------------
@bot.tree.error
async def on_app_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CheckFailure):
        msg = "Perintah ini khusus admin / owner server."
    else:
        log.exception("Command error: %s", error)
        msg = "Ada error internal, coba lagi."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except discord.HTTPException:
        pass


# ------------------------------------------------------------------
# Modal (input privat — tidak tampil di channel)
# ------------------------------------------------------------------
class PersonaModal(discord.ui.Modal, title="Tambah / Edit Role"):
    nama = discord.ui.TextInput(label="Nama role", max_length=32, placeholder="contoh: sarkas")
    instruksi = discord.ui.TextInput(
        label="Instruksi (system prompt)", style=discord.TextStyle.paragraph, max_length=4000)

    async def on_submit(self, interaction: discord.Interaction):
        name = self.nama.value.strip().lower().replace(" ", "-")
        ins = self.instruksi.value.strip()
        if not name or not ins:
            await interaction.response.send_message("Nama dan instruksi tidak boleh kosong.", ephemeral=True)
            return
        bot.store.set_persona(name, ins)
        await interaction.response.send_message(
            f"Role **{name}** tersimpan. Aktifkan dengan `/sumi role nama:{name}`.", ephemeral=True)


class ApiKeyModal(discord.ui.Modal, title="Ganti API Key Gemini"):
    kunci = discord.ui.TextInput(label="API key Gemini baru", min_length=20, max_length=200)

    async def on_submit(self, interaction: discord.Interaction):
        key = self.kunci.value.strip()
        await interaction.response.defer(ephemeral=True)
        ping = [{"role": "user", "parts": [{"text": "ping"}]}]
        res = await generate(bot.gsession, key, bot.model(), "", ping, max_tokens=16)
        if res.status in (400, 401, 403):
            await interaction.followup.send(f"Key ditolak, tidak disimpan. {res.text}", ephemeral=True)
            return
        bot.store.set("api_key", key)
        warn = "" if res.status == 200 else f" (tes mengembalikan status {res.status}; key tetap disimpan)"
        await interaction.followup.send(f"API key diganti: `{mask(key)}`{warn}", ephemeral=True)


# ------------------------------------------------------------------
# Command OWNER / ADMIN saja: /sumi ...
# ------------------------------------------------------------------
class AdminGroup(app_commands.Group):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return is_admin(interaction)


admin = AdminGroup(
    name="sumi",
    description="Pengaturan Sumi (khusus admin)",
    default_permissions=discord.Permissions(administrator=True),
    guild_only=True,
)
bot.tree.add_command(admin)


async def persona_ac(interaction: discord.Interaction, current: str):
    return [app_commands.Choice(name=n, value=n)
            for n in bot.store.persona_names() if current.lower() in n.lower()][:25]


@admin.command(name="aktif", description="Aktifkan Sumi")
async def cmd_aktif(interaction: discord.Interaction):
    bot.store.set("active", "1")
    await interaction.response.send_message("Sumi aktif.", ephemeral=True)


@admin.command(name="nonaktif", description="Nonaktifkan Sumi (tidak membalas apa pun)")
async def cmd_nonaktif(interaction: discord.Interaction):
    bot.store.set("active", "0")
    await interaction.response.send_message("Kumo nonaktif. `/sumi aktif` untuk menyalakan lagi.", ephemeral=True)


@admin.command(name="status", description="Lihat status Sumi")
async def cmd_status(interaction: discord.Interaction):
    msgs, notes = bot.store.counts()
    src = "database" if bot.store.get("api_key") else ".env"
    roles = ", ".join(bot.store.persona_names())
    text = (
        "**Status Sumi**\n"
        f"Aktif: {'ya' if bot.is_active() else 'tidak'}\n"
        f"Role: `{bot.persona_name()}` (tersedia: {roles})\n"
        f"Model: `{bot.model()}`\n"
        f"API key: `{mask(bot.api_key())}` (dari {src})\n"
        f"Memori: {msgs} pesan, {notes} catatan"
    )
    await interaction.response.send_message(text, ephemeral=True)


@admin.command(name="role", description="Ganti role/persona Sumi (sarkas, dll)")
@app_commands.describe(nama="Nama role")
@app_commands.autocomplete(nama=persona_ac)
async def cmd_role(interaction: discord.Interaction, nama: str):
    nama = nama.strip().lower()
    if bot.store.get_persona(nama) is None:
        await interaction.response.send_message(
            f"Role `{nama}` tidak ada. Tersedia: {', '.join(bot.store.persona_names())}", ephemeral=True)
        return
    bot.store.set("persona", nama)
    await interaction.response.send_message(f"Role aktif: **{nama}**", ephemeral=True)


@admin.command(name="role_tambah", description="Tambah/edit role dengan instruksimu (buka form)")
async def cmd_role_tambah(interaction: discord.Interaction):
    await interaction.response.send_modal(PersonaModal())


@admin.command(name="model", description="Ganti model Gemini")
@app_commands.describe(nama="Contoh: gemini-3.5-flash-lite")
async def cmd_model(interaction: discord.Interaction, nama: str):
    nama = nama.strip().removeprefix("models/")
    await interaction.response.defer(ephemeral=True)
    ping = [{"role": "user", "parts": [{"text": "ping"}]}]
    res = await generate(bot.gsession, bot.api_key(), nama, "", ping, max_tokens=16)
    if res.status in (400, 404):
        await interaction.followup.send(f"Model ditolak, tidak disimpan. {res.text}", ephemeral=True)
        return
    bot.store.set("model", nama)
    await interaction.followup.send(f"Model diganti ke `{nama}`.", ephemeral=True)


@admin.command(name="apikey", description="Ganti API key Gemini (form privat)")
async def cmd_apikey(interaction: discord.Interaction):
    await interaction.response.send_modal(ApiKeyModal())


# ------------------------------------------------------------------
if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise SystemExit("DISCORD_TOKEN kosong. Isi di .env atau Variables hosting.")
    bot.run(DISCORD_TOKEN)