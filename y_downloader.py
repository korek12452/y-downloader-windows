#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Y Downloader — Windows Desktop App
Python + yt-dlp | Dark Bangla UI | Bulk queue | Pause/Resume (continue)
Video: YouTube, Facebook, Instagram, TikTok, X, Vimeo + 1000+ sites (yt-dlp)
Torrent: magnet link (libtorrent থাকলে; না থাকলে মেসেজ দেখাবে)
"""
import os
import sys
import threading
import queue
import subprocess
import traceback

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
except Exception:
    tk = None

APP_NAME = "Y Downloader"
VERSION = "1.0"

# ---------- helpers ----------
def default_download_dir():
    home = os.path.expanduser("~")
    d = os.path.join(home, "Downloads", "Y Downloader")
    os.makedirs(d, exist_ok=True)
    return d

def find_ffmpeg():
    # imageio-ffmpeg বান্ডল করা ffmpeg
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:
        pass
    # সিস্টেমে থাকলে
    from shutil import which
    return which("ffmpeg")

def human(n):
    if not n:
        return "?"
    for u in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"

def format_selector(quality, h264, has_ffmpeg):
    """quality: best/1080/720/480/mp3"""
    if quality == "mp3":
        return "bestaudio/best"
    h = {"best": None, "1080": 1080, "720": 720, "480": 480}[quality]
    codec = "[vcodec^=avc1]" if h264 else ""
    if has_ffmpeg:
        # ভিডিও+অডিও আলাদা হলে merge হবে
        if h:
            return (f"bestvideo[height<={h}]{codec}+bestaudio/"
                    f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best")
        return f"bestvideo{codec}+bestaudio/bestvideo+bestaudio/best"
    else:
        # ffmpeg ছাড়া: এক ফাইলের progressive ফরম্যাট
        if h:
            return f"best[height<={h}][ext=mp4]/best[height<={h}]/best"
        return "best[ext=mp4]/best"


class DownloadJob:
    def __init__(self, url, quality, h264, playlist, outdir):
        self.url = url
        self.quality = quality
        self.h264 = h264
        self.playlist = playlist
        self.outdir = outdir
        self.title = url
        self.status = "অপেক্ষায়"      # অপেক্ষায়/চলছে/থামানো/শেষ/ভুল
        self.percent = 0.0
        self.speed = ""
        self.eta = ""
        self.size = ""
        self.error = ""
        self.pause_flag = threading.Event()
        self.cancel_flag = threading.Event()
        self.row = None  # UI row widgets dict


class Downloader:
    """yt-dlp engine — UI ছাড়াও টেস্ট করা যায়"""
    def __init__(self, on_update=None):
        self.on_update = on_update or (lambda job: None)
        self.ffmpeg = find_ffmpeg()

    def run_job(self, job: DownloadJob):
        import yt_dlp
        job.status = "চলছে"
        job.error = ""
        self.on_update(job)

        def hook(d):
            if job.cancel_flag.is_set():
                raise yt_dlp.utils.DownloadCancelled()
            if job.pause_flag.is_set():
                raise yt_dlp.utils.DownloadCancelled()
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                done = d.get("downloaded_bytes") or 0
                if total:
                    job.percent = done * 100.0 / total
                    job.size = f"{human(done)} / {human(total)}"
                sp = d.get("speed")
                job.speed = f"{human(sp)}/s" if sp else ""
                eta = d.get("eta")
                job.eta = f"{eta}s বাকি" if eta is not None else ""
                info = d.get("info_dict") or {}
                if info.get("title"):
                    job.title = info["title"]
                self.on_update(job)
            elif d.get("status") == "finished":
                job.percent = 100.0
                self.on_update(job)

        opts = {
            "format": format_selector(job.quality, job.h264, bool(self.ffmpeg)),
            "outtmpl": os.path.join(job.outdir, "%(title).150B [%(id)s].%(ext)s"),
            "noplaylist": not job.playlist,
            "continuedl": True,          # pause-এর পর resume এখান থেকে
            "progress_hooks": [hook],
            "quiet": True,
            "no_warnings": True,
            "retries": 10,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 4,
        }
        if self.ffmpeg:
            opts["ffmpeg_location"] = self.ffmpeg
            opts["merge_output_format"] = "mp4"
            if job.quality == "mp3":
                opts["postprocessors"] = [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }]
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(job.url, download=False)
                if info:
                    if info.get("_type") == "playlist" and job.playlist:
                        job.title = info.get("title") or job.url
                    elif info.get("title"):
                        job.title = info["title"]
                    self.on_update(job)
                ydl.download([job.url])
            if job.pause_flag.is_set():
                job.status = "থামানো"
            elif job.cancel_flag.is_set():
                job.status = "বাতিল"
            else:
                job.status = "শেষ ✅"
                job.percent = 100.0
        except Exception as e:
            if job.pause_flag.is_set():
                job.status = "থামানো"   # .part ফাইল থেকে resume হবে
            elif job.cancel_flag.is_set():
                job.status = "বাতিল"
            else:
                job.status = "ভুল ❌"
                job.error = str(e)[:300]
        self.on_update(job)
        return job


# ---------- Torrent (optional libtorrent) ----------
def torrent_available():
    try:
        import libtorrent  # noqa
        return True
    except Exception:
        return False

def run_torrent(magnet, outdir, on_progress, stop_flag):
    import libtorrent as lt
    import time
    ses = lt.session({"listen_interfaces": "0.0.0.0:6881"})
    params = lt.parse_magnet_uri(magnet)
    params.save_path = outdir
    h = ses.add_torrent(params)
    while not stop_flag.is_set():
        s = h.status()
        on_progress(s.progress * 100, human(s.download_rate) + "/s",
                    s.name or magnet[:60], s.num_peers)
        if s.is_seeding:
            break
        time.sleep(1)
    return h.status().progress * 100


# ================= UI (professional, reference-style) =================
BG = "#0b0d17"; CARD = "#151826"; CARD2 = "#1e2236"; LINE = "#262b42"
TXT = "#eef0fa"; MUT = "#98a0ba"; ACC = "#8b5cf6"; ACC2 = "#ec4899"
GREEN = "#22c55e"; AMBER = "#f59e0b"; RED = "#ef4444"; CYAN = "#38bdf8"
THUMB_COLORS = ["#f97316", "#3b82f6", "#ec4899", "#22c55e", "#8b5cf6", "#06b6d4", "#eab308"]

def _lerp(c1, c2, t):
    a = [int(c1[i:i+2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i+2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i]-a[i])*t) for i in range(3))

def gradient(canvas, w, h, c1, c2):
    canvas.delete("grad")
    steps = max(2, int(w // 4))
    for i in range(steps):
        x = i * w / steps
        canvas.create_rectangle(x, 0, x + w/steps + 1, h,
                                fill=_lerp(c1, c2, i/steps), outline="", tags="grad")

def site_of(url):
    u = url.lower()
    for name, keys in [("YouTube", ["youtube", "youtu.be"]), ("Facebook", ["facebook", "fb.watch"]),
                       ("Instagram", ["instagram"]), ("TikTok", ["tiktok"]),
                       ("X", ["twitter", "x.com"]), ("Vimeo", ["vimeo"])]:
        if any(k in u for k in keys):
            return name
    return "Web"

class Pill(tk.Canvas):
    """rounded status badge"""
    def __init__(self, parent, text, bg):
        super().__init__(parent, width=86, height=22, bg=CARD, highlightthickness=0)
        self._draw(text, bg)
    def _draw(self, text, bg):
        self.delete("all")
        w, h, r = 86, 22, 11
        self.create_oval(0, 0, 2*r, h, fill=bg, outline="")
        self.create_oval(w-2*r, 0, w, h, fill=bg, outline="")
        self.create_rectangle(r, 0, w-r, h, fill=bg, outline="")
        self.create_text(w/2, h/2, text=text, fill="white",
                         font=("Segoe UI", 8, "bold"))
    def set(self, text, bg):
        self._draw(text, bg)

class GradientBar(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, height=7, bg=CARD, highlightthickness=0)
        self.pct = 0.0
        self.bind("<Configure>", lambda e: self._draw())
    def set(self, pct):
        self.pct = max(0.0, min(100.0, pct)); self._draw()
    def _draw(self):
        self.delete("all")
        w = self.winfo_width(); h = 7
        if w < 10: return
        self.create_rectangle(0, 0, w, h, fill=CARD2, outline="")
        fw = w * self.pct / 100.0
        if fw > 2:
            steps = max(2, int(fw // 6))
            for i in range(steps):
                x = i * fw / steps
                self.create_rectangle(x, 0, x + fw/steps + 1, h,
                                      fill=_lerp(ACC, ACC2, i/steps), outline="")

class App:
    def __init__(self, root):
        self.root = root
        root.title(f"{APP_NAME} v{VERSION}")
        root.geometry("1020x720"); root.minsize(800, 560)
        root.configure(bg=BG)
        self.jobs = []; self.job_queue = queue.Queue()
        self.engine = Downloader(on_update=lambda j: self.root.after(0, self.refresh_row, j))
        self.outdir = tk.StringVar(value=default_download_dir())
        self.quality = tk.StringVar(value="best")
        self.h264 = tk.BooleanVar(value=True)
        self.playlist = tk.BooleanVar(value=False)
        self._build()
        for _ in range(2):  # একসাথে ২টা ডাউনলোড
            threading.Thread(target=self._worker, daemon=True).start()
        self._tick_stats()

    # ---------- build ----------
    def _build(self):
        # gradient header
        head = tk.Canvas(self.root, height=64, bg=BG, highlightthickness=0)
        head.pack(fill="x")
        def draw_head(e=None):
            gradient(head, head.winfo_width(), 64, "#1b1035", "#0b0d17")
            head.delete("ht")
            head.create_oval(18, 14, 54, 50, fill=ACC, outline="", tags="ht")
            head.create_text(36, 32, text="⬇", fill="white",
                             font=("Segoe UI", 17, "bold"), tags="ht")
            head.create_text(66, 24, anchor="w", text="Y Downloader", fill=TXT,
                             font=("Segoe UI", 16, "bold"), tags="ht")
            head.create_text(66, 45, anchor="w",
                             text="Video ও Torrent — সব ডাউনলোডার", fill=MUT,
                             font=("Segoe UI", 9), tags="ht")
            head.create_text(head.winfo_width()-18, 32, anchor="e", text="PRO",
                             fill=AMBER, font=("Segoe UI", 12, "bold"), tags="ht")
        head.bind("<Configure>", draw_head)

        bar = tk.Frame(self.root, bg=BG); bar.pack(fill="x", padx=18, pady=(10, 4))
        self.tab_video = tk.Button(bar, text="🎬  Video", bd=0, fg="white", bg=ACC,
                                   font=("Segoe UI", 11, "bold"), padx=26, pady=8,
                                   activebackground=ACC2,
                                   command=lambda: self.show_tab("video"))
        self.tab_video.pack(side="left")
        self.tab_torrent = tk.Button(bar, text="🧲  Torrent", bd=0, fg=MUT, bg=CARD,
                                     font=("Segoe UI", 11, "bold"), padx=26, pady=8,
                                     activebackground=CARD2,
                                     command=lambda: self.show_tab("torrent"))
        self.tab_torrent.pack(side="left", padx=(8, 0))
        tk.Button(bar, text="📁 ফোল্ডার খুলুন", bg=CARD, fg=TXT, bd=0, padx=14, pady=8,
                  activebackground=ACC, command=self.open_folder).pack(side="right")
        tk.Button(bar, text="⚙️ সেটিংস", bg=CARD, fg=TXT, bd=0, padx=14, pady=8,
                  activebackground=ACC, command=self.choose_folder).pack(side="right", padx=6)

        self.video_frame = tk.Frame(self.root, bg=BG)
        self.torrent_frame = tk.Frame(self.root, bg=BG)
        self._build_video(self.video_frame)
        self._build_torrent(self.torrent_frame)
        self.video_frame.pack(fill="both", expand=True, padx=18, pady=6)

        # stats footer
        foot = tk.Frame(self.root, bg=CARD); foot.pack(fill="x", side="bottom")
        self.stats = tk.Label(foot, text="↓ 0 B/s    সব 0 · চলছে 0 · শেষ 0",
                              bg=CARD, fg=MUT, font=("Segoe UI", 9))
        self.stats.pack(side="left", padx=16, pady=7)
        tk.Label(foot, textvariable=self.outdir, bg=CARD, fg=MUT,
                 font=("Segoe UI", 9)).pack(side="right", padx=16)

    def show_tab(self, which):
        if which == "video":
            self.torrent_frame.pack_forget()
            self.video_frame.pack(fill="both", expand=True, padx=18, pady=6)
            self.tab_video.configure(bg=ACC, fg="white")
            self.tab_torrent.configure(bg=CARD, fg=MUT)
        else:
            self.video_frame.pack_forget()
            self.torrent_frame.pack(fill="both", expand=True, padx=18, pady=6)
            self.tab_torrent.configure(bg=ACC, fg="white")
            self.tab_video.configure(bg=CARD, fg=MUT)

    def _build_video(self, f):
        tk.Label(f, text="লিংক paste করুন… (অনেক লিংক হলে প্রতি লাইনে একটা — bulk)",
                 bg=BG, fg=MUT, font=("Segoe UI", 10)).pack(anchor="w")
        box = tk.Frame(f, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="x", pady=(5, 10))
        self.url_text = tk.Text(box, height=3, bg=CARD, fg=TXT, insertbackground=TXT,
                                bd=0, font=("Segoe UI", 11), wrap="none")
        self.url_text.pack(side="left", fill="both", expand=True, padx=12, pady=9)
        tk.Button(box, text="📋 Paste", bg=CARD2, fg=TXT, bd=0, padx=16, pady=10,
                  activebackground=ACC, command=self.paste).pack(side="left", padx=5)
        tk.Button(box, text="⬇  Download", bg=ACC, fg="white", bd=0, padx=24, pady=10,
                  font=("Segoe UI", 11, "bold"), activebackground=ACC2,
                  command=self.add_jobs).pack(side="left", padx=(0, 10))

        q = tk.Frame(f, bg=BG); q.pack(fill="x")
        tk.Label(q, text="QUALITY", bg=BG, fg=MUT,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.q_btns = {}
        for val, lab in [("best", "Best"), ("1080", "1080p"), ("720", "720p"),
                         ("480", "480p"), ("mp3", "MP3")]:
            b = tk.Button(q, text=lab, bd=0, padx=14, pady=5,
                          font=("Segoe UI", 10, "bold"),
                          command=lambda v=val: self.set_quality(v))
            b.pack(side="left", padx=3); self.q_btns[val] = b
        self.set_quality("best")
        tk.Checkbutton(q, text="এডিটিং-উপযোগী (H.264)", variable=self.h264, bg=BG, fg=TXT,
                       selectcolor=CARD2, activebackground=BG,
                       activeforeground=TXT).pack(side="left", padx=(14, 4))
        tk.Checkbutton(q, text="পুরো playlist", variable=self.playlist, bg=BG, fg=TXT,
                       selectcolor=CARD2, activebackground=BG,
                       activeforeground=TXT).pack(side="left")
        tk.Label(f, text="YouTube · Facebook · Instagram · TikTok · X · Vimeo · +1000 সাইট",
                 bg=BG, fg=MUT, font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))

        head = tk.Frame(f, bg=BG); head.pack(fill="x", pady=(16, 6))
        tk.Label(head, text="Downloads", bg=BG, fg=TXT,
                 font=("Segoe UI", 14, "bold")).pack(side="left")
        self.count_lbl = tk.Label(head, text="", bg=BG, fg=MUT, font=("Segoe UI", 9))
        self.count_lbl.pack(side="left", padx=10, pady=(5, 0))
        tk.Button(head, text="শেষ হওয়াগুলো মুছুন", bg=CARD, fg=TXT, bd=0, padx=12, pady=5,
                  activebackground=ACC, command=self.clear_done).pack(side="right")

        wrap = tk.Frame(f, bg=BG); wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.list_frame = tk.Frame(self.canvas, bg=BG)
        self.list_frame.bind("<Configure>",
                             lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfig(self.win, width=e.width))
        self.empty = tk.Label(self.list_frame,
                              text="এখনো কিছু নেই — উপরে লিংক দিয়ে Download চাপুন 🎬",
                              bg=BG, fg=MUT, font=("Segoe UI", 11))
        self.empty.pack(pady=40)

    def _build_torrent(self, f):
        tk.Label(f, text="Magnet link paste করুন", bg=BG, fg=MUT,
                 font=("Segoe UI", 10)).pack(anchor="w")
        box = tk.Frame(f, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="x", pady=(5, 10))
        self.magnet_text = tk.Text(box, height=2, bg=CARD, fg=TXT, insertbackground=TXT,
                                   bd=0, font=("Segoe UI", 11), wrap="none")
        self.magnet_text.pack(side="left", fill="both", expand=True, padx=12, pady=9)
        tk.Button(box, text="⬇  Download", bg=ACC, fg="white", bd=0, padx=24, pady=10,
                  font=("Segoe UI", 11, "bold"), activebackground=ACC2,
                  command=self.add_torrent).pack(side="left", padx=(0, 10))
        cards = tk.Frame(f, bg=BG); cards.pack(fill="x", pady=8)
        feats = [("🧲", "টরেন্ট — ফুল স্পিড", "বেশি peer, দ্রুত tracker"),
                 ("⏸", "Pause · Resume", "নেট গেলেও যেখানে থেমেছিল সেখান থেকে"),
                 ("📁", "Downloads ফোল্ডার", "সব ফাইল এক জায়গায়"),
                 ("🔄", "অটো আপডেট ইঞ্জিন", "yt-dlp প্রতিবার আপডেট হয়")]
        for i, (icon, t, s) in enumerate(feats):
            c = tk.Frame(cards, bg=CARD, highlightbackground=LINE, highlightthickness=1)
            c.grid(row=0, column=i, sticky="nsew", padx=4, pady=4)
            cards.columnconfigure(i, weight=1)
            tk.Label(c, text=icon, bg=CARD, fg=AMBER, font=("Segoe UI", 16)).pack(anchor="w", padx=12, pady=(10, 2))
            tk.Label(c, text=t, bg=CARD, fg=TXT, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12)
            tk.Label(c, text=s, bg=CARD, fg=MUT, font=("Segoe UI", 8),
                     wraplength=190, justify="left").pack(anchor="w", padx=12, pady=(2, 10))
        if torrent_available():
            msg = "✅ Torrent ইঞ্জিন তৈরি — magnet link দিলেই ডাউনলোড হবে।"
        else:
            msg = ("⚠️ Torrent ইঞ্জিন (libtorrent) এই বিল্ডে নেই।\n"
                   "চালু করতে:  pip install libtorrent  তারপর অ্যাপ আবার খুলুন। Video পুরোপুরি চলবে।")
        tk.Label(f, text=msg, bg=BG, fg=MUT, font=("Segoe UI", 10),
                 justify="left").pack(anchor="w", pady=8)
        self.torrent_status = tk.Label(f, text="", bg=BG, fg=TXT, font=("Segoe UI", 11))
        self.torrent_status.pack(anchor="w")

    # ---------- actions ----------
    def set_quality(self, v):
        self.quality.set(v)
        for val, b in self.q_btns.items():
            if val == v:
                b.configure(bg=ACC, fg="white", activebackground=ACC2)
            else:
                b.configure(bg=CARD, fg=MUT, activebackground=CARD2)

    def paste(self):
        try:
            self.url_text.insert("end", self.root.clipboard_get() + "\n")
        except Exception:
            pass

    def open_folder(self):
        d = self.outdir.get(); os.makedirs(d, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(d)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", d])
        else:
            subprocess.Popen(["xdg-open", d])

    def choose_folder(self):
        d = filedialog.askdirectory(initialdir=self.outdir.get())
        if d:
            self.outdir.set(d)

    def add_jobs(self):
        raw = self.url_text.get("1.0", "end").strip()
        urls = [u.strip() for u in raw.replace(",", "\n").splitlines() if u.strip()]
        if not urls:
            messagebox.showinfo(APP_NAME, "আগে লিংক paste করুন স্যার।")
            return
        if self.empty.winfo_exists():
            self.empty.destroy()
        for u in urls:
            job = DownloadJob(u, self.quality.get(), self.h264.get(),
                              self.playlist.get(), self.outdir.get())
            self.jobs.append(job)
            self._make_row(job)
            self.job_queue.put(job)
        self.url_text.delete("1.0", "end")
        self._update_counts()

    def add_torrent(self):
        magnet = self.magnet_text.get("1.0", "end").strip()
        if not magnet.startswith("magnet:"):
            messagebox.showinfo(APP_NAME, "সঠিক magnet link দিন স্যার।")
            return
        if not torrent_available():
            messagebox.showwarning(APP_NAME,
                "libtorrent নেই — pip install libtorrent করে অ্যাপ আবার খুলুন।")
            return
        stop = threading.Event()
        def prog(pct, speed, name, peers):
            self.root.after(0, lambda: self.torrent_status.configure(
                text=f"{name}\n{pct:.1f}% · {speed} · {peers} peer"))
        threading.Thread(target=lambda: run_torrent(
            magnet, self.outdir.get(), prog, stop), daemon=True).start()
        self.torrent_status.configure(text="শুরু হচ্ছে…")

    def _worker(self):
        while True:
            job = self.job_queue.get()
            if job.status == "বাতিল":
                continue
            job.pause_flag.clear()
            self.engine.run_job(job)
            self.root.after(0, self._update_counts)

    def _make_row(self, job):
        idx = len(self.jobs) - 1
        card = tk.Frame(self.list_frame, bg=CARD,
                        highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="x", pady=4, padx=2)
        # colored thumbnail block
        thumb = tk.Canvas(card, width=86, height=62, bg=THUMB_COLORS[idx % len(THUMB_COLORS)],
                          highlightthickness=0)
        thumb.pack(side="left", padx=10, pady=10)
        thumb.create_text(43, 24, text="🎬", font=("Segoe UI", 16))
        thumb.create_text(43, 47, text=site_of(job.url).upper(), fill="white",
                          font=("Segoe UI", 7, "bold"))
        mid = tk.Frame(card, bg=CARD); mid.pack(side="left", fill="both", expand=True, pady=8)
        title = tk.Label(mid, text=job.title, bg=CARD, fg=TXT, anchor="w",
                         font=("Segoe UI", 10, "bold"))
        title.pack(fill="x")
        info = tk.Label(mid, text=f"{site_of(job.url)} · অপেক্ষায়…", bg=CARD, fg=MUT,
                        anchor="w", font=("Segoe UI", 9))
        info.pack(fill="x", pady=(1, 5))
        bar = GradientBar(mid); bar.pack(fill="x", padx=(0, 12))
        right = tk.Frame(card, bg=CARD); right.pack(side="right", padx=10, pady=8)
        pill = Pill(right, "অপেক্ষায়", "#475569"); pill.pack()
        btns = tk.Frame(right, bg=CARD); btns.pack(pady=(7, 0))
        pause_btn = tk.Button(btns, text="⏸", bg=CARD2, fg=TXT, bd=0, width=3,
                              activebackground=ACC,
                              command=lambda j=job: self.toggle_pause(j))
        pause_btn.pack(side="left")
        tk.Button(btns, text="📁", bg=CARD2, fg=TXT, bd=0, width=3,
                  activebackground=ACC, command=self.open_folder).pack(side="left", padx=4)
        tk.Button(btns, text="✕", bg=CARD2, fg=TXT, bd=0, width=3,
                  activebackground=RED,
                  command=lambda j=job: self.cancel(j)).pack(side="left")
        job.row = {"frame": card, "title": title, "info": info,
                   "bar": bar, "pill": pill, "pause": pause_btn}

    def refresh_row(self, job):
        if not job.row:
            return
        r = job.row
        r["title"].configure(text=job.title[:105])
        parts = [site_of(job.url)]
        if job.size: parts.append(job.size)
        if job.speed: parts.append("↓ " + job.speed)
        if job.eta: parts.append(job.eta)
        if job.error: parts.append(job.error[:100])
        r["info"].configure(text="  ·  ".join(parts))
        r["bar"].set(job.percent)
        st = job.status
        if st == "চলছে":
            r["pill"].set(f"চলছে {job.percent:.0f}%", ACC)
            r["pause"].configure(text="⏸")
        elif st.startswith("শেষ"):
            r["pill"].set("শেষ ✅", GREEN); r["pause"].configure(text="▶")
        elif st == "থামানো":
            r["pill"].set("থামানো", AMBER); r["pause"].configure(text="▶")
        elif st.startswith("ভুল"):
            r["pill"].set("ভুল ❌", RED); r["pause"].configure(text="↻")
        elif st == "বাতিল":
            r["pill"].set("বাতিল", "#475569")
        else:
            r["pill"].set("অপেক্ষায়", "#475569")

    def toggle_pause(self, job):
        if job.status == "চলছে":
            job.pause_flag.set()
        elif job.status in ("থামানো", "ভুল ❌"):
            job.pause_flag.clear(); job.cancel_flag.clear()
            job.status = "অপেক্ষায়"; self.refresh_row(job)
            self.job_queue.put(job)

    def cancel(self, job):
        job.cancel_flag.set()
        if job.status in ("অপেক্ষায়", "থামানো"):
            job.status = "বাতিল"; self.refresh_row(job)
        self._update_counts()

    def clear_done(self):
        for job in list(self.jobs):
            if job.status.startswith("শেষ") or job.status == "বাতিল":
                if job.row:
                    job.row["frame"].destroy()
                self.jobs.remove(job)
        self._update_counts()

    def _update_counts(self):
        total = len(self.jobs)
        running = sum(1 for j in self.jobs if j.status == "চলছে")
        done = sum(1 for j in self.jobs if j.status.startswith("শেষ"))
        self.count_lbl.configure(
            text=f"সব {total} · চলছে {running} · শেষ {done}" if total else "")

    def _tick_stats(self):
        running = [j for j in self.jobs if j.status == "চলছে"]
        done = sum(1 for j in self.jobs if j.status.startswith("শেষ"))
        speeds = " + ".join(j.speed for j in running if j.speed) or "0 B/s"
        self.stats.configure(
            text=f"↓ {speeds}    সব {len(self.jobs)} · চলছে {len(running)} · শেষ {done}")
        self.root.after(1000, self._tick_stats)


def main():
    if tk is None:
        print("tkinter নেই — Python আবার ইনস্টল করুন (tcl/tk সহ)।")
        return
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
