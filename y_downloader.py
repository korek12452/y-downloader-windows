#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VideoNamai — Windows Desktop App
Python + yt-dlp | Sidebar UI (reference design) | Bulk queue | Pause/Resume (continue)
Video: YouTube, Facebook, Instagram, TikTok, X, Vimeo + 1000+ sites (yt-dlp)
Torrent: magnet link (libtorrent থাকলে; না থাকলে মেসেজ দেখাবে)
"""
import os
import sys
import time
import threading
import queue
import subprocess
import traceback
import socket, ssl, datetime, shutil
import re, html as _html
import hashlib
import urllib.request, urllib.error
from urllib.parse import urlparse, urljoin, unquote
from shutil import which

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
except Exception:
    tk = None

APP_NAME = "VideoNamai"
VERSION = "1.7"

# ---------- helpers ----------
def default_download_dir():
    home = os.path.expanduser("~")
    d = os.path.join(home, "Downloads", "VideoNamai")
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
    return which("ffmpeg")

def find_js_runtime():
    """YouTube-এর JS challenge সমাধানে Deno (সেরা) বা Node 22+ লাগে।
    বান্ডল করা deno.exe (PyInstaller _MEIPASS / exe-র পাশে) আগে খোঁজে,
    তারপর PATH, তারপর Windows-এর চেনা জায়গা। ফেরত: (নাম, পথ) বা (None, None)"""
    names = {"deno": ["deno.exe", "deno"], "node": ["node.exe", "node"]}
    search_dirs = []
    if getattr(sys, "_MEIPASS", None):
        search_dirs.append(sys._MEIPASS)
    try:
        search_dirs.append(os.path.dirname(os.path.abspath(sys.argv[0])))
    except Exception:
        pass
    search_dirs.append(os.path.dirname(os.path.abspath(__file__)))
    for runtime in ("deno", "node"):
        for d in search_dirs:
            for n in names[runtime]:
                p = os.path.join(d, n)
                if os.path.isfile(p):
                    return runtime, p
        p = which(runtime)
        if p:
            return runtime, p
    if sys.platform.startswith("win"):
        home = os.path.expanduser("~")
        candidates = [
            ("deno", os.path.join(home, ".deno", "bin", "deno.exe")),
            ("node", r"C:\Program Files\nodejs\node.exe"),
            ("node", os.path.join(home, "AppData", "Local", "Programs",
                                  "nodejs", "node.exe")),
        ]
        for runtime, p in candidates:
            if os.path.isfile(p):
                return runtime, p
    return None, None

def impersonate_target():
    """curl_cffi থাকলে আসল Chrome-এর মতো TLS fingerprint — YouTube
    মাঝপথে সংযোগ কেটে দেওয়া (Remote end closed) কমায়।"""
    try:
        import curl_cffi  # noqa: F401
        from yt_dlp.networking.impersonate import ImpersonateTarget
        return ImpersonateTarget.from_str("chrome")
    except Exception:
        return None


def app_data_dir():
    base=os.environ.get("APPDATA") or os.path.expanduser("~")
    d=os.path.join(base,"VideoNamai"); os.makedirs(d,exist_ok=True); return d
def cookies_file_path():
    return os.path.join(app_data_dir(),"cookies.txt")
def find_bgutil_home():
    roots=[]
    if getattr(sys,"_MEIPASS",None): roots.append(sys._MEIPASS)
    try: roots.append(os.path.dirname(os.path.abspath(sys.argv[0])))
    except Exception: pass
    roots += [os.path.dirname(os.path.abspath(__file__)), os.path.expanduser("~")]
    for r in roots:
        for cand in [os.path.join(r,"bgutil","server"),os.path.join(r,"bgutil-ytdlp-pot-provider","server"),os.path.join(r,"server")]:
            if os.path.isdir(os.path.join(cand,"src")) or os.path.isdir(os.path.join(cand,"build")):
                return cand
    return None
LOG_PATH=None
def log_line(msg):
    global LOG_PATH
    try:
        if not LOG_PATH: LOG_PATH=os.path.join(default_download_dir(),"y-downloader-log.txt")
        m=str(msg)
        if "cookie:" in m.lower() or "authorization:" in m.lower(): m="[redacted header]"
        with open(LOG_PATH,"a",encoding="utf-8") as f:
            f.write(datetime.datetime.now().isoformat(timespec="seconds")+" "+m+"\n")
    except Exception: pass
class YLogger:
    def debug(self,m): log_line(m)
    def info(self,m): log_line(m)
    def warning(self,m): log_line("WARN "+str(m))
    def error(self,m): log_line("ERROR "+str(m))
def test_connection():
    out=[]
    try:
        import yt_dlp; out.append("yt-dlp: "+yt_dlp.version.__version__)
    except Exception as e: out.append("yt-dlp: MISSING "+str(e))
    out.append("JS runtime: "+str(find_js_runtime()))
    out.append("bgutil PO-token: "+str(find_bgutil_home() or "not bundled/found"))
    out.append("ffmpeg: "+str(find_ffmpeg() or "missing"))
    for k in ("HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy","ALL_PROXY"):
        if os.environ.get(k): out.append(f"Proxy env {k} set (VPN/proxy hote pare)")
    for host in ("www.youtube.com","i.ytimg.com"):
        try:
            ips=socket.getaddrinfo(host,443,proto=socket.IPPROTO_TCP)
            out.append(f"DNS {host}: OK {sorted(set(x[4][0] for x in ips))[:3]}")
        except Exception as e: out.append(f"DNS {host}: FAIL {e}")
        try:
            ctx=ssl.create_default_context()
            with socket.create_connection((host,443),timeout=10) as sock:
                with ctx.wrap_socket(sock,server_hostname=host) as ss:
                    cert=ss.getpeercert(); issuer=dict(x[0] for x in cert.get("issuer",()))
                    ss.sendall(f"GET /robots.txt HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\nUser-Agent: Mozilla/5.0\r\n\r\n".encode())
                    data=ss.recv(200).decode("iso-8859-1","replace").splitlines()
                    out.append(f"HTTPS {host}: {data[0] if data else 'EMPTY RESPONSE'} issuer={issuer.get('organizationName') or issuer.get('commonName')}")
        except Exception as e: out.append(f"HTTPS {host}: FAIL {type(e).__name__}: {e}")
    out.append("Tip: HTTPS EMPTY/FAIL hole VPN/proxy bondho, antivirus HTTPS/SSL scanning-e VideoNamai allow korun.")
    txt="\n".join(out); log_line("TEST\n"+txt); return txt

# কোন ভুলে আবার চেষ্টা করলে লাভ আছে
_RETRYABLE = ("remote end closed", "unable to download api page",
              "unable to download webpage", "connection reset",
              "connection aborted", "timed out", "timeout", "eof occurred",
              "403", "429", "sign in to confirm", "not a bot",
              "page needs to be reloaded", "requested format is not available",
              "no video formats", "wrong_version_number", "ssl", "curl: (35)", "http error 5", "temporary failure",
              "name or service not known", "getaddrinfo failed",
              "could not copy", "cookie database", "dpapi",
              "failed to decrypt", "app-bound")

def is_retryable(msg):
    m = (msg or "").lower()
    return any(k in m for k in _RETRYABLE)

def friendly_error(msg, browser="none"):
    """কাঁচা ইংরেজি error-এর বদলে বাংলায় কারণ + করণীয়"""
    m = (msg or "").lower()
    if "remote end closed" in m or "unable to download api page" in m \
            or "connection reset" in m or "connection aborted" in m:
        return ("YouTube মাঝপথে সংযোগ কেটে দিয়েছে। VPN থাকলে বন্ধ করুন, "
                "অ্যান্টিভাইরাসের HTTPS/SSL scanning-এ VideoNamai allow করুন, "
                "তারপর আবার Download চাপুন। তবু না হলে ফোনের hotspot দিয়ে "
                "একবার দেখুন — চললে সমস্যা আপনার নেটে।")
    if "sign in to confirm" in m or "not a bot" in m or "captcha" in m:
        return ("YouTube বট-চেক দিচ্ছে। উপরে 🍪 cookies.txt আনুন বাটনে "
                "cookies.txt ফাইলটা দিন, তারপর আবার চেষ্টা করুন। "
                "(Chrome/Edge-এর কুকি Windows-এ আটকায়, ওগুলো বেছে লাভ নেই।)")
    if "could not copy" in m or "cookie database" in m or "dpapi" in m \
            or "failed to decrypt" in m:
        return ("ব্রাউজারের কুকি Windows-এর সুরক্ষায় আটকে গেছে — "
                "ব্রাউজার লগইন 'বন্ধ' রেখে আবার চেষ্টা করুন, "
                "অথবা 🍪 cookies.txt ফাইল ব্যবহার করুন।")
    if "403" in m:
        return ("YouTube এই অনুরোধ আটকে দিয়েছে (403)। একটু পরে আবার "
                "চেষ্টা করুন, না হলে 🍪 cookies.txt ফাইল দিয়ে দেখুন।")
    if "429" in m:
        return "অনেক বেশি অনুরোধ গেছে (429) — কয়েক মিনিট অপেক্ষা করে আবার চেষ্টা করুন।"
    if "private video" in m or "video unavailable" in m or "removed" in m:
        return "ভিডিওটা প্রাইভেট/মুছে ফেলা/পাওয়া যাচ্ছে না — লিংকটা ব্রাউজারে খুলে দেখুন।"
    if "age" in m and ("confirm" in m or "restricted" in m or "sign in" in m):
        return "বয়স-সীমাবদ্ধ ভিডিও — 🍪 cookies.txt ফাইল দিয়ে চেষ্টা করুন।"
    if "requested format is not available" in m or "no video formats" in m:
        return ("এই কোয়ালিটির ফরম্যাট পাওয়া যাচ্ছে না — Quality 'Best' রেখে "
                "আবার চেষ্টা করুন।")
    if "unsupported url" in m or "is not a valid url" in m:
        return "এই লিংকটা সাপোর্ট করে না — সরাসরি ভিডিওর লিংক দিন (চ্যানেল/পেজের লিংক নয়)।"
    if "timed out" in m or "timeout" in m or "getaddrinfo" in m \
            or "temporary failure" in m:
        return "ইন্টারনেট সংযোগে সমস্যা — নেট চেক করে আবার চেষ্টা করুন।"
    return (msg or "অজানা সমস্যা")[:220]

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


# ---------- ছবি ডাউনলোড (সরাসরি লিংক / পেজের og:image) ----------
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif"}
_MIME_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
             "image/gif": ".gif", "image/bmp": ".bmp", "image/avif": ".avif",
             "image/svg+xml": ".svg"}
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

def is_direct_image_url(url):
    try:
        return os.path.splitext(urlparse(url).path)[1].lower() in IMAGE_EXTS
    except Exception:
        return False

def _http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9,bn;q=0.8",
        "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8"})
    return urllib.request.urlopen(req, timeout=timeout)

def find_og_image(page_url):
    """পেজের HTML থেকে og:image / twitter:image বের করে (না পেলে None)।
    শুধু প্রকাশ্যে দেখা যায় এমন পেজে কাজ করে — লগইন-বন্ধ পেজে নয়।"""
    with _http_get(page_url) as r:
        ctype = (r.headers.get_content_type() or "").lower()
        if ctype.startswith("image/"):
            return page_url
        raw = r.read(2 * 1024 * 1024)
        final_url = r.geturl()
    text = raw.decode("utf-8", "ignore")
    found = {}
    for tag in re.findall(r"<meta[^>]+>", text, re.I):
        key_m = re.search(r'(?:property|name)\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        val_m = re.search(r'content\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        if key_m and val_m:
            found.setdefault(key_m.group(1).strip().lower(),
                             _html.unescape(val_m.group(1).strip()))
    for key in ("og:image:secure_url", "og:image", "twitter:image",
                "twitter:image:src"):
        if found.get(key):
            return urljoin(final_url, found[key])
    return None

def _image_filename(url, ctype):
    name = unquote(os.path.basename(urlparse(url).path)) or "image"
    name = re.sub(r'[\\/:*?"<>|]+', " ", name).strip() or "image"
    stem, ext = os.path.splitext(name)
    if ext.lower() not in IMAGE_EXTS and ext.lower() != ".svg":
        ext = _MIME_EXT.get((ctype or "").lower(), ".jpg")
        name = (stem or "image") + ext
    return name[:120]

def _unique_path(outdir, name):
    stem, ext = os.path.splitext(name)
    path = os.path.join(outdir, name)
    n = 1
    while os.path.exists(path):
        path = os.path.join(outdir, f"{stem} ({n}){ext}")
        n += 1
    return path


# ---------- thumbnail ----------
def _thumb_png_path(key):
    d = os.path.join(app_data_dir(), "thumbs")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, hashlib.md5(key.encode("utf-8", "ignore")).hexdigest() + ".png")

def _make_thumb_png(src_path, dest, w=300, h=144):
    """যেকোনো ছবি (jpg/webp/png) -> নির্দিষ্ট মাপের PNG (Tk দেখাতে পারে)।
    PIL থাকলে PIL, না থাকলে বান্ডল করা ffmpeg। সফল হলে dest, নাহলে None।"""
    try:
        from PIL import Image
        im = Image.open(src_path).convert("RGB")
        scale = max(w / im.width, h / im.height)
        im = im.resize((max(w, round(im.width * scale)),
                        max(h, round(im.height * scale))))
        x = (im.width - w) // 2; y = (im.height - h) // 2
        im.crop((x, y, x + w, y + h)).save(dest, "PNG")
        return dest
    except Exception:
        pass
    ff = find_ffmpeg()
    if not ff:
        return None
    try:
        subprocess.run([ff, "-y", "-v", "error", "-i", src_path,
                        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,"
                               f"crop={w}:{h}", "-frames:v", "1", dest],
                       timeout=30, check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return dest if os.path.isfile(dest) and os.path.getsize(dest) else None
    except Exception:
        return None

def fetch_thumbnail(job, on_update=None):
    """job.thumbnail_url থেকে ছবি নামিয়ে PNG বানিয়ে job.thumb_path-এ রাখে।
    আলাদা থ্রেডে চলে; ব্যর্থ হলে নীরবে বাদ (রঙিন প্লেসহোল্ডার থাকবে)।"""
    url = getattr(job, "thumbnail_url", "")
    if not url or getattr(job, "_thumb_fetching", False):
        return
    job._thumb_fetching = True
    def work():
        try:
            dest = _thumb_png_path(url)
            if not (os.path.isfile(dest) and os.path.getsize(dest)):
                with _http_get(url, timeout=20) as r:
                    raw = r.read(4 * 1024 * 1024)
                if not raw:
                    return
                tmp = dest + ".src"
                with open(tmp, "wb") as f:
                    f.write(raw)
                try:
                    if not _make_thumb_png(tmp, dest):
                        return
                finally:
                    try: os.remove(tmp)
                    except OSError: pass
            job.thumb_path = dest
            if on_update:
                on_update(job)
        except Exception as e:
            log_line(f"THUMB FAIL {url} :: {e}")
        finally:
            job._thumb_fetching = False
    threading.Thread(target=work, daemon=True).start()

def thumb_from_file(job, path, on_update=None):
    """নামানো ছবি ফাইল থেকেই thumbnail বানায় (image job-এর জন্য)।"""
    if not path or not os.path.isfile(path):
        return
    def work():
        try:
            dest = _thumb_png_path("file:" + os.path.abspath(path))
            if _make_thumb_png(path, dest):
                job.thumb_path = dest
                if on_update:
                    on_update(job)
        except Exception:
            pass
    threading.Thread(target=work, daemon=True).start()

class DownloadJob:
    def __init__(self, url, quality, h264, playlist, outdir, browser="none"):
        self.url = url
        self.quality = quality
        self.h264 = h264
        self.playlist = playlist
        self.outdir = outdir
        self.browser = browser or "none"   # none/chrome/edge/firefox (cookies)
        self.title = url
        self.status = "অপেক্ষায়"      # অপেক্ষায়/চলছে/থামানো/শেষ/ভুল
        self.percent = 0.0
        self.speed = ""
        self.eta = ""
        self.size = ""
        self.error = ""
        self.attempt = 0
        self.pause_flag = threading.Event()
        self.cancel_flag = threading.Event()
        self.row = None  # UI row widgets dict
        self.thumbnail_url = ""   # yt-dlp info["thumbnail"]
        self.thumb_path = ""      # লোকাল PNG thumbnail (UI দেখায়)
        self.filepath = ""        # নামানো ফাইলের পথ (Play বাটন)
        self._thumb_fetching = False


# আবার চেষ্টার কৌশল: ১) স্বাভাবিক+impersonate  ২) অন্য player client
# ৩) আরেক client সেট, impersonate ছাড়া (কিছু নেটে ওটাই চলে)
_STRATEGIES = [
    {"clients": ["mweb","web_safari","tv","web_embedded"], "impersonate": True, "proxy": None, "close": False},
    {"clients": ["web_safari","visionos","tv_samsung","web"], "impersonate": True, "proxy": "", "close": True},
    {"clients": ["tv","web_embedded","android_vr","visionos"], "impersonate": False, "proxy": "", "close": True},
    {"clients": None, "impersonate": False, "proxy": "", "close": True},
    {"clients": ["mweb","web"], "impersonate": False, "proxy": None, "close": True},
]

class Downloader:
    """yt-dlp engine — UI ছাড়াও টেস্ট করা যায়"""
    def __init__(self, on_update=None):
        self.on_update = on_update or (lambda job: None)
        self.ffmpeg = find_ffmpeg()
        self.js_runtime, self.js_path = find_js_runtime()

    def build_opts(self, job, hook, attempt):
        strat = _STRATEGIES[min(attempt, len(_STRATEGIES) - 1)]
        opts = {
            "format": format_selector(job.quality, job.h264, bool(self.ffmpeg)),
            "outtmpl": os.path.join(job.outdir, "%(title).150B [%(id)s] %(format_id)s.%(ext)s"),
            "noplaylist": not job.playlist,
            "continuedl": True,          # pause-এর পর resume এখান থেকে
            "progress_hooks": [hook],
            "quiet": True, "verbose": True, "logger": YLogger(),
            "no_warnings": True,
            # --- সংযোগ কেটে যাওয়া / Remote end closed-এর বিরুদ্ধে ---
            "retries": 30,
            "fragment_retries": 30,
            "extractor_retries": 5,
            "file_access_retries": 3,
            "socket_timeout": 30,
            "http_chunk_size": 0,
            "retry_sleep_functions": {"http": lambda n: min(2 * n, 5),
                                      "fragment": lambda n: min(2 * n, 5)},
            "windowsfilenames": True,
            "trim_file_name": 150,
            "cachedir": os.path.join(app_data_dir(), "cache"),
            "force_ipv4": True,          # কিছু নেটে IPv6-তে YouTube আটকায়
            "sleep_interval_requests": 0,
            "concurrent_fragment_downloads": 16, "buffersize": 1048576,
            "geo_bypass": True,
            "http_headers": {
                "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                               "Chrome/131.0.0.0 Safari/537.36"),
                "Accept-Language": "en-US,en;q=0.9,bn;q=0.8",
            },
        }
        if strat["impersonate"]:
            target = impersonate_target()
            if target is not None:
                opts["impersonate"] = target
        ea={}
        if strat["clients"]: ea["youtube"]={"player_client": strat["clients"]}
        bg=find_bgutil_home()
        if bg: ea["youtubepot-bgutilscript"]={"server_home":[bg]}
        if ea: opts["extractor_args"]=ea
        if strat.get("proxy") is not None: opts["proxy"]=strat["proxy"]
        if strat.get("close"): opts["http_headers"]["Connection"]="close"
        if self.js_runtime:
            opts["js_runtimes"] = {self.js_runtime: {"path": self.js_path}}
            opts["remote_components"] = ["ejs:github"]
        if job.browser == "cookiesfile" and os.path.isfile(cookies_file_path()):
            opts["cookiefile"]=cookies_file_path()
        elif job.browser and job.browser != "none":
            opts["cookiesfrombrowser"] = (job.browser,)
        if self.ffmpeg:
            opts["ffmpeg_location"] = self.ffmpeg
            opts["merge_output_format"] = "mp4"
            if job.quality == "mp3":
                opts["postprocessors"] = [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }]
        return opts

    def download_image(self, job, image_url=None):
        """ছবি নামায় job.outdir-এ। image_url না দিলে job.url সরাসরি ছবি
        হলে সেটাই, নাহলে পেজের og:image খোঁজে। সফল হলে True।"""
        url = image_url or job.url
        if not image_url and not is_direct_image_url(url):
            job.error = "পেজে ছবি খোঁজা হচ্ছে…"
            self.on_update(job)
            url = find_og_image(url)
            if not url:
                raise Exception("এই পেজে ছবি (og:image) পাওয়া যায়নি — "
                                "সরাসরি ছবির লিংক দিন।")
        os.makedirs(job.outdir, exist_ok=True)
        with _http_get(url) as r:
            ctype = (r.headers.get_content_type() or "").lower()
            if ctype and not ctype.startswith("image/") \
                    and not is_direct_image_url(url):
                raise Exception("লিংকটা ছবি নয় (লগইন লাগতে পারে) — "
                                "সরাসরি ছবির লিংক দিন।")
            if ctype == "text/html":
                raise Exception("ছবির বদলে পেজ এসেছে (লগইন লাগতে পারে) — "
                                "সরাসরি ছবির লিংক দিন।")
            name = _image_filename(r.geturl(), ctype)
            dest = _unique_path(job.outdir, name)
            part = dest + ".part"
            total = int(r.headers.get("Content-Length") or 0)
            job.title = "🖼 " + name
            job.error = ""
            done = 0
            try:
                with open(part, "wb") as f:
                    while True:
                        if job.cancel_flag.is_set() or job.pause_flag.is_set():
                            raise InterruptedError()
                        chunk = r.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            job.percent = done * 100.0 / total
                            job.size = f"{human(done)} / {human(total)}"
                        else:
                            job.size = human(done)
                        self.on_update(job)
            except BaseException:
                try:
                    os.remove(part)
                except OSError:
                    pass
                raise
        if done == 0:
            try:
                os.remove(part)
            except OSError:
                pass
            raise Exception("খালি ফাইল এসেছে — লিংকটা চেক করুন।")
        os.replace(part, dest)
        job.filepath = dest
        job.thumbnail_url = url
        thumb_from_file(job, dest, self.on_update)
        job.percent = 100.0
        job.size = human(done)
        log_line(f"IMAGE OK {url} -> {dest}")
        return True

    def run_job(self, job: DownloadJob):
        job.status = "চলছে"
        job.error = ""
        self.on_update(job)

        # ছবি: সরাসরি ছবির লিংক সবসময়; "Image" বেছে নিলে পেজের og:image
        if is_direct_image_url(job.url) or job.quality == "image":
            try:
                yt = re.search(r"(?:youtube\.com/(?:watch\?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})", job.url)
                if job.quality == "image" and yt and not is_direct_image_url(job.url):
                    vid = yt.group(1)
                    try:
                        self.download_image(job, f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg")
                    except urllib.error.HTTPError:
                        self.download_image(job, f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
                else:
                    self.download_image(job)
                job.status = "শেষ ✅"
                job.error = ""
            except InterruptedError:
                job.status = "থামানো" if job.pause_flag.is_set() else "বাতিল"
                job.error = ""
            except Exception as e:
                job.status = "ভুল ❌"
                job.error = friendly_error(str(e), job.browser) \
                    if "og:image" not in str(e) and "ছবি" not in str(e) else str(e)[:220]
                log_line(f"IMAGE FAIL {job.url} :: {e}")
            self.on_update(job)
            return job

        import yt_dlp

        def hook(d):
            if job.cancel_flag.is_set() or job.pause_flag.is_set():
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
                if info.get("thumbnail") and not job.thumbnail_url:
                    job.thumbnail_url = info["thumbnail"]
                    fetch_thumbnail(job, self.on_update)
                self.on_update(job)
            elif d.get("status") == "finished":
                job.percent = 100.0
                self.on_update(job)

        last_error = ""
        for attempt in range(8):
            if job.pause_flag.is_set() or job.cancel_flag.is_set():
                break
            job.attempt = attempt + 1
            if attempt:
                job.error = f"আবার চেষ্টা {attempt + 1}/৫…"
                job.speed = ""; job.eta = ""
                self.on_update(job)
                time.sleep(min(2*attempt,6))
                if job.pause_flag.is_set() or job.cancel_flag.is_set():
                    break
            try:
                opts = self.build_opts(job, hook, attempt)
                def pp_hook(d):
                    info = d.get("info_dict") or {}
                    if d.get("status") == "finished" and info.get("filepath"):
                        job.filepath = info["filepath"]
                opts["postprocessor_hooks"] = [pp_hook]
                with yt_dlp.YoutubeDL(opts) as ydl:
                    # একবারেই তথ্য+ডাউনলোড (আগে দুইবার ডাকায় সংযোগ
                    # কাটার সুযোগ দ্বিগুণ ছিল — সেটাই ছিল মূল বাগ)
                    info = ydl.extract_info(job.url, download=True)
                if info and info.get("title"):
                    job.title = info["title"]
                if info:
                    entry = info
                    if info.get("entries"):
                        entry = next((e for e in info["entries"] if e), info)
                    if entry.get("thumbnail") and not job.thumbnail_url:
                        job.thumbnail_url = entry["thumbnail"]
                        fetch_thumbnail(job, self.on_update)
                    for rd in (entry.get("requested_downloads") or []):
                        if rd.get("filepath"):
                            job.filepath = rd["filepath"]
                    if not job.filepath and entry.get("filepath"):
                        job.filepath = entry["filepath"]
                last_error = ""
                break
            except Exception as e:
                if job.pause_flag.is_set() or job.cancel_flag.is_set():
                    last_error = ""
                    break
                last_error = str(e); log_line(f"ATTEMPT {attempt+1} FAIL {job.url} :: {last_error}")
                _m = last_error.lower()
                if job.browser not in ("none", "cookiesfile") and any(
                        k in _m for k in ("could not copy", "cookie database",
                                          "dpapi", "failed to decrypt",
                                          "app-bound")):
                    # Chrome/Edge কুকি Windows-এ আটকালে কুকি ছাড়াই আবার
                    job.browser = "none"
                    log_line("Cookie blocked by Windows; retrying without cookies")
                    continue
                if not is_retryable(last_error):
                    break

        if job.pause_flag.is_set():
            job.status = "থামানো"   # .part ফাইল থেকে resume হবে
            job.error = ""
        elif job.cancel_flag.is_set():
            job.status = "বাতিল"
            job.error = ""
        elif last_error:
            # ভিডিও না মিললে পেজের ছবি (og:image) নামিয়ে দেওয়ার চেষ্টা —
            # যেমন ছবির পোস্টের লিংক দিলে
            try:
                job.error = "ভিডিও মেলেনি, পেজের ছবি খোঁজা হচ্ছে…"
                self.on_update(job)
                self.download_image(job)
                job.status = "শেষ ✅"
                job.error = ""
            except Exception:
                job.status = "ভুল ❌"
                job.error = friendly_error(last_error, job.browser)
        else:
            job.status = "শেষ ✅"
            job.percent = 100.0
            job.error = ""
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


# ================= UI (VideoNamai — reference design) =================
# Left dark-blue sidebar + light main area, big green Download Now.
NAVY = "#03245e"; NAVY2 = "#0a3d8f"; BLUE = "#0b6bff"; BLUE_D = "#0a4fb8"
MAIN_BG = "#eef6ff"; CARD = "#ffffff"; LINE = "#d3e2f5"; LINE2 = "#b9d2f2"
TXT = "#10233f"; MUT = "#5b6b82"; GREEN = "#22c40e"; GREEN_D = "#0da30a"
YELLOW = "#ffc400"; AMBER = "#f59e0b"; RED = "#e63b3b"; SKY = "#dff1ff"
THUMB_COLORS = ["#f97316", "#3b82f6", "#ec4899", "#22c55e", "#8b5cf6", "#06b6d4", "#eab308"]
FONT = "Segoe UI"

# Sir's logo (transparent PNG, embedded so the .exe always carries it)
_LOGO_B64 = (
    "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"
    "rCz4NQAAAABJRU5ErkJggg=="
)

def _lerp(c1, c2, t):
    a = [int(c1[i:i+2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i+2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i]-a[i])*t) for i in range(3))

def _shade(c, f):
    a = [int(c[i:i+2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v*f))) for v in a)

def _round_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2,
           x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)

def site_of(url):
    u = url.lower()
    for name, keys in [("YouTube", ["youtube", "youtu.be"]), ("Facebook", ["facebook", "fb.watch"]),
                       ("Instagram", ["instagram"]), ("TikTok", ["tiktok"]),
                       ("X", ["twitter", "x.com"]), ("Vimeo", ["vimeo"])]:
        if any(k in u for k in keys):
            return name
    return "Web"

class RBtn(tk.Canvas):
    """Rounded button (Tk buttons are square; the reference is rounded)."""
    def __init__(self, parent, w, h, text, command, bg=BLUE, fg="white",
                 font=(FONT, 11, "bold"), sub=None, sub_font=(FONT, 8),
                 align="center", radius=12, parent_bg=MAIN_BG, border=None,
                 grad=None, star=False, icon_top=False):
        super().__init__(parent, width=w, height=h, bg=parent_bg,
                         highlightthickness=0, cursor="hand2")
        self.w, self.h, self.text, self.sub = w, h, text, sub
        self.command, self.bg_c, self.fg_c = command, bg, fg
        self.font, self.sub_font, self.align = font, sub_font, align
        self.radius, self.border, self._hover = radius, border, False
        self.grad, self.star, self.icon_top = grad, star, icon_top
        self._draw()
        self.bind("<Button-1>", lambda e: self.command())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def set_colors(self, bg, fg, border=None):
        self.bg_c, self.fg_c, self.border = bg, fg, border
        self._draw()

    def set_text(self, text):
        self.text = text
        self._draw()

    def _draw(self):
        self.delete("all")
        bg = _shade(self.bg_c, 0.92) if self._hover else self.bg_c
        _round_rect(self, 1, 1, self.w-1, self.h-1, self.radius,
                    fill=bg, outline=self.border or bg, width=1)
        if self.grad:
            for i in range(2, self.h-2, 3):
                t = i / max(1, self.h)
                inset = self.radius * (1 - min(1, min(i, self.h-i) / self.radius)) if min(i, self.h-i) < self.radius else 0
                self.create_line(2+inset, i, self.w-2-inset, i,
                                 fill=_lerp(self.grad[0], self.grad[1], t), width=3)
            _round_rect(self, 1, 1, self.w-1, self.h-1, self.radius,
                        fill="", outline=self.border or _shade(bg, 0.8), width=1)
        if self.star:
            self.create_text(20, self.h/2, text="★", fill=YELLOW,
                             font=(FONT, 17, "bold"))
        x, anchor = (18, "w") if self.align == "left" else (self.w/2, "center")
        if self.sub:
            ty, sy = (40, self.h-38) if self.icon_top else (self.h/2 - 10, self.h/2 + 13)
            self.create_text(x, ty, text=self.text, fill=self.fg_c,
                             font=self.font, anchor=anchor, justify="center")
            sub_fg = self.fg_c if self.fg_c == "white" else TXT
            self.create_text(x, sy, text=self.sub, fill=sub_fg,
                             font=self.sub_font, anchor=anchor, justify="center")
        else:
            self.create_text(x, self.h/2, text=self.text, fill=self.fg_c,
                             font=self.font, anchor=anchor)

class Pill(tk.Canvas):
    """rounded status badge"""
    def __init__(self, parent, text, bg):
        super().__init__(parent, width=92, height=24, bg=CARD, highlightthickness=0)
        self._draw(text, bg)
    def _draw(self, text, bg):
        self.delete("all")
        _round_rect(self, 1, 1, 91, 23, 11, fill=bg, outline="")
        self.create_text(46, 12, text=text, fill="white", font=(FONT, 8, "bold"))
    def set(self, text, bg):
        self._draw(text, bg)

class GradientBar(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, height=8, bg=CARD, highlightthickness=0)
        self.pct = 0.0
        self.bind("<Configure>", lambda e: self._draw())
    def set(self, pct):
        self.pct = max(0.0, min(100.0, pct)); self._draw()
    def _draw(self):
        self.delete("all")
        w = self.winfo_width(); h = 8
        if w < 10: return
        _round_rect(self, 0, 0, w, h, 4, fill="#dbe8fa", outline="")
        fw = w * self.pct / 100.0
        if fw > 8:
            steps = max(2, int(fw // 6))
            for i in range(steps):
                x = i * fw / steps
                self.create_rectangle(x, 0, x + fw/steps + 1, h,
                                      fill=_lerp(BLUE, "#38bdf8", i/steps), outline="")

class App:
    def __init__(self, root):
        self.root = root
        root.title(f"{APP_NAME} v{VERSION} — Download • Watch • Enjoy")
        root.geometry("1320x880"); root.minsize(1120, 720)
        root.configure(bg=MAIN_BG)
        self.jobs = []; self.job_queue = queue.Queue()
        self.engine = Downloader(on_update=lambda j: self.root.after(0, self.refresh_row, j))
        self.outdir = tk.StringVar(value=default_download_dir())
        self.quality = tk.StringVar(value="best")
        self.h264 = tk.BooleanVar(value=True)
        self.playlist = tk.BooleanVar(value=False)
        self.browser_options = {"বন্ধ (ডিফল্ট, কুকি নয়)": "none",
                                "cookies.txt ফাইল": "cookiesfile",
                                "Firefox": "firefox", "Chrome": "chrome",
                                "Edge": "edge"}
        self.browser_label = tk.StringVar(value="বন্ধ (ডিফল্ট, কুকি নয়)")
        self.logo_img = None
        try:
            self.logo_img = tk.PhotoImage(data=_LOGO_B64)
            root.iconphoto(True, self.logo_img)
        except Exception:
            pass
        self._build()
        for _ in range(2):  # একসাথে ২টা ডাউনলোড
            threading.Thread(target=self._worker, daemon=True).start()
        self._tick_stats()

    # ---------- build ----------
    def _build(self):
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(1, weight=1)
        self._build_sidebar()
        self.main = tk.Frame(self.root, bg=MAIN_BG)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.pages = {}
        for name in ("home", "history", "image", "settings", "about"):
            page = tk.Frame(self.main, bg=MAIN_BG)
            page.place(relwidth=1, relheight=1)
            self.pages[name] = page
        self._build_home(self.pages["home"])
        self._build_history(self.pages["history"])
        self._build_image(self.pages["image"])
        self._build_settings(self.pages["settings"])
        self._build_about(self.pages["about"])
        self._build_statusbar()
        self.show_page("home")

    def _build_sidebar(self):
        bar = tk.Canvas(self.root, width=262, bg=NAVY, highlightthickness=0)
        bar.grid(row=0, column=0, sticky="ns")
        self._sidebar = bar
        bar.bind("<Configure>", lambda e: self._draw_sidebar())
        self.nav_btns = {}
        for key, label in [("home", "⌂    Home"),
                           ("history", "⬇    Download History"),
                           ("image", "🖼    Image Downloader"),
                           ("settings", "⚙    Settings"),
                           ("about", "ⓘ    About")]:
            b = RBtn(bar, 228, 50, label, lambda k=key: self.show_page(k),
                     bg=NAVY, fg="white", font=(FONT, 12, "bold"),
                     align="left", radius=11, parent_bg=NAVY)
            self.nav_btns[key] = b

    def _draw_sidebar(self):
        cv = self._sidebar
        w, h = 262, cv.winfo_height()
        if h < 100:
            return
        cv.delete("bg")
        for i in range(0, h, 4):
            cv.create_rectangle(0, i, w, i+4, outline="", tags="bg",
                                fill=_lerp("#021a4d", "#0a49b8", (i/h)**1.4))
        # bottom wave
        pts = []
        for x in range(0, w+1, 8):
            import math
            pts += [x, h-190 + 46*math.sin(x/w*2.6)]
        cv.create_polygon(pts+[w, h, 0, h], fill="#073a96", outline="", tags="bg")
        pts2 = []
        for x in range(0, w+1, 8):
            import math
            pts2 += [x, h-178 + 46*math.sin(x/w*2.6)]
        cv.create_line(pts2, fill="#2f7fe8", width=2, smooth=True, tags="bg")
        if self.logo_img is not None:
            cv.create_image(w/2, 84, image=self.logo_img, tags="bg")
        tmp = cv.create_text(0, -100, anchor="w", text="Video", font=(FONT, 24, "bold"))
        tw = cv.bbox(tmp)[2]; cv.delete(tmp)
        tmp = cv.create_text(0, -100, anchor="w", text="Namai", font=(FONT, 24, "bold"))
        tw2 = cv.bbox(tmp)[2]; cv.delete(tmp)
        sx = (w - tw - tw2) / 2
        cv.create_text(sx, 178, anchor="w", text="Video", fill="white",
                       font=(FONT, 24, "bold"), tags="bg")
        cv.create_text(sx+tw, 178, anchor="w", text="Namai", fill=YELLOW,
                       font=(FONT, 24, "bold"), tags="bg")
        cv.create_text(w/2, 204, text="Download • Watch • Enjoy", fill="#d7e7ff",
                       font=(FONT, 10, "italic"), tags="bg")
        for i, key in enumerate(("home", "history", "image", "settings", "about")):
            cv.create_window(w/2, 262+i*62, window=self.nav_btns[key], tags="bg")
        cv.create_text(58, h-132, anchor="w", text="Your Favorite", fill="white",
                       font=(FONT, 16, "bold italic"), angle=9, tags="bg")
        cv.create_text(44, h-98, anchor="w", text="Videos,", fill="white",
                       font=(FONT, 16, "bold italic"), angle=9, tags="bg")
        cv.create_text(140, h-104, anchor="w", text="Anytime!", fill=YELLOW,
                       font=(FONT, 16, "bold italic"), angle=9, tags="bg")
        cv.create_line(52, h-78, 196, h-92, fill=YELLOW, width=3, smooth=True, tags="bg")
        cv.create_oval(w/2-27, h-66, w/2+27, h-12, fill="#0b5ed7",
                       outline="#3d8bff", width=2, tags="bg")
        cv.create_polygon(w/2-8, h-52, w/2-8, h-26, w/2+14, h-39,
                          fill="white", outline="", tags="bg")
        cv.tag_lower("bg")

    def show_page(self, name):
        for key, b in self.nav_btns.items():
            if key == name:
                b.set_colors(BLUE, "white"); b.grad=("#1e90ff", "#0b5cff"); b._draw()
            else:
                b.grad=None; b.set_colors("#04306f", "white")
        if name == "history":
            self._refresh_history()
        self.pages[name].tkraise()
        if name == "home":
            self.url_text.focus_set()

    def _build_statusbar(self):
        foot = tk.Frame(self.root, bg="#f4f9ff", height=38,
                        highlightbackground=LINE, highlightthickness=1)
        foot.grid(row=1, column=0, columnspan=2, sticky="ew")
        foot.pack_propagate(False)
        dot = tk.Canvas(foot, width=24, height=24, bg="#f4f9ff", highlightthickness=0)
        dot.pack(side="left", padx=(16, 6), pady=7)
        dot.create_oval(1, 1, 23, 23, fill=GREEN_D, outline="")
        dot.create_text(12, 12, text="✓", fill="white", font=(FONT, 12, "bold"))
        self.stats = tk.Label(foot, text="Ready to Download", bg="#f4f9ff",
                              fg=TXT, font=(FONT, 11, "bold"))
        self.stats.pack(side="left")
        tk.Button(foot, text="?  Help", bg="#f4f9ff", fg=BLUE, bd=0,
                  font=(FONT, 11, "bold"), activebackground="#f4f9ff",
                  command=lambda: self.show_page("about")).pack(side="right", padx=(8, 18))
        tk.Label(foot, text="🌐  Language: English  ▾", bg="#f4f9ff", fg=TXT,
                 font=(FONT, 11)).pack(side="right", padx=10)
        tk.Button(foot, text="📁", bg="#f4f9ff", fg=BLUE, bd=0,
                  font=(FONT, 12), activebackground="#f4f9ff",
                  command=self.open_folder).pack(side="right", padx=4)

    # ---------- home ----------
    def _build_home(self, f):
        banner = tk.Canvas(f, height=168, bg=SKY, highlightthickness=0)
        banner.pack(fill="x")
        banner.bind("<Configure>", lambda e: self._draw_banner(banner))
        body = tk.Frame(f, bg=MAIN_BG)
        body.pack(fill="both", expand=True, padx=28, pady=(16, 12))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(3, weight=1)
        left = tk.Frame(body, bg=MAIN_BG)
        left.grid(row=0, column=0, sticky="new", padx=(0, 22))

        tk.Label(left, text="🔗  Paste Video URL Here", bg=MAIN_BG, fg=TXT,
                 font=(FONT, 14, "bold")).pack(anchor="w")
        box = tk.Frame(left, bg=CARD, highlightbackground=LINE2, highlightthickness=1)
        box.pack(fill="x", pady=(7, 16))
        tk.Label(box, text="🔗", bg=CARD, fg=MUT, font=(FONT, 13)).pack(side="left", padx=(12, 2))
        self.url_text = tk.Text(box, height=1, bg=CARD, fg=TXT, insertbackground=TXT,
                                bd=0, highlightthickness=0, relief="flat", font=(FONT, 12), wrap="none")
        self.url_text.pack(side="left", fill="both", expand=True, padx=6, pady=13)
        RBtn(box, 112, 46, "📋 Paste", self.paste, bg=BLUE, radius=9,
             parent_bg=CARD, grad=("#1e90ff", "#0b5cff")).pack(side="left", padx=(4, 8), pady=7)

        qhead = tk.Frame(left, bg=MAIN_BG); qhead.pack(fill="x")
        tk.Label(qhead, text="◆  Select Quality:", bg=MAIN_BG, fg=TXT,
                 font=(FONT, 13, "bold")).pack(side="left")
        tk.Checkbutton(qhead, text="পুরো playlist", variable=self.playlist,
                       bg=MAIN_BG, fg=MUT, selectcolor=CARD,
                       activebackground=MAIN_BG, font=(FONT, 9)).pack(side="right")
        tk.Checkbutton(qhead, text="এডিটিং-উপযোগী (H.264)", variable=self.h264,
                       bg=MAIN_BG, fg=MUT, selectcolor=CARD,
                       activebackground=MAIN_BG, font=(FONT, 9)).pack(side="right", padx=10)

        q = tk.Frame(left, bg=MAIN_BG); q.pack(fill="x", pady=(7, 6))
        self.q_btns = {}
        for val, lab, sub in [("best", "Best", "(1080p/4K)"),
                              ("1080", "1080p", "(FHD)"),
                              ("720", "720p", "(HD)"),
                              ("480", "480p", "(SD)"),
                              ("mp3", "♫ MP3", "(Audio)")]:
            b = RBtn(q, 126, 62, lab, lambda v=val: self.set_quality(v),
                     bg=CARD, fg=TXT, font=(FONT, 14, "bold"), sub=sub,
                     sub_font=(FONT, 9), radius=11, border=LINE2,
                     star=(val == "best"))
            b.pack(side="left", padx=(0, 9))
            self.q_btns[val] = b
        self.set_quality("best")

        dl = tk.Frame(left, bg=MAIN_BG); dl.pack(pady=(12, 4))
        for side in ("left",):
            sp = tk.Canvas(dl, width=44, height=64, bg=MAIN_BG, highlightthickness=0)
            sp.pack(side=side)
            for dy, ln in [(-16, 22), (0, 28), (16, 22)]:
                sp.create_line(38, 32+dy, 38-ln, 32+dy*1.5, fill="#37c90f", width=5,
                               capstyle="round")
        RBtn(dl, 470, 66, "⬇    Download Now    ›", self.add_jobs, bg=GREEN,
             font=(FONT, 23, "bold"), radius=33,
             grad=("#4be01a", "#0da30a"), border="#0a8f08").pack(side="left", padx=8)
        sp = tk.Canvas(dl, width=44, height=64, bg=MAIN_BG, highlightthickness=0)
        sp.pack(side="left")
        for dy, ln in [(-16, 22), (0, 28), (16, 22)]:
            sp.create_line(6, 32+dy, 6+ln, 32+dy*1.5, fill="#37c90f", width=5,
                           capstyle="round")

        # Quick Actions (right column, like the reference)
        qa = tk.Frame(body, bg=MAIN_BG)
        qa.grid(row=0, column=1, sticky="ne")
        tk.Label(qa, text="⚡ Quick Actions", bg=MAIN_BG, fg=TXT,
                 font=(FONT, 14, "bold")).pack(anchor="w", pady=(0, 8))
        cards = tk.Frame(qa, bg=MAIN_BG); cards.pack()
        self.qa_image = RBtn(cards, 138, 158, "🖼", lambda: self.set_quality("image"),
                             bg=CARD, fg=BLUE, font=(FONT, 30), sub="Download\nImages\n(All Photos)",
                             sub_font=(FONT, 11, "bold"), radius=13, border=LINE2, icon_top=True)
        self.qa_image.pack(side="left", padx=(0, 12))
        RBtn(cards, 138, 158, "🕘", lambda: self.show_page("history"),
             bg=CARD, fg=BLUE, font=(FONT, 30), sub="View\nHistory\n(Your Downloads)",
             sub_font=(FONT, 11, "bold"), radius=13, border=LINE2, icon_top=True).pack(side="left")
        tk.Label(qa, text="অনেক লিংক হলে প্রতি লাইনে একটা (bulk) · +1000 সাইট",
                 bg=MAIN_BG, fg=MUT, font=(FONT, 8)).pack(pady=(8, 0))

        # Download Progress card
        card = tk.Frame(body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        card.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(14, 12))
        body.grid_rowconfigure(1, weight=1)
        chead = tk.Frame(card, bg=CARD); chead.pack(fill="x", padx=16, pady=(11, 2))
        tk.Label(chead, text="⬇  Download Progress", bg=CARD, fg=TXT,
                 font=(FONT, 14, "bold")).pack(side="left")
        self.count_lbl = tk.Label(chead, text="", bg=CARD, fg=MUT, font=(FONT, 9))
        self.count_lbl.pack(side="left", padx=10, pady=(5, 0))
        wrap = tk.Frame(card, bg=CARD)
        wrap.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.canvas = tk.Canvas(wrap, bg=CARD, highlightthickness=0, height=104)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.list_frame = tk.Frame(self.canvas, bg=CARD)
        self.list_frame.bind("<Configure>",
                             lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfig(self.win, width=e.width))
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all(
            "<MouseWheel>", lambda ev: self.canvas.yview_scroll(
                -1 if ev.delta > 0 else 1, "units")))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))
        self.empty = tk.Label(self.list_frame,
                              text="এখনো কিছু নেই — উপরে লিংক দিয়ে Download Now চাপুন 🎬",
                              bg=CARD, fg=MUT, font=(FONT, 11))
        self.empty.pack(pady=26)

        # Download History card (home, like the reference)
        hcard = tk.Frame(body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        hcard.grid(row=2, column=0, columnspan=2, sticky="ew")
        hhead = tk.Frame(hcard, bg=CARD); hhead.pack(fill="x", padx=16, pady=(10, 2))
        tk.Label(hhead, text="🕘  Download History", bg=CARD, fg=TXT,
                 font=(FONT, 14, "bold")).pack(side="left")
        tk.Button(hhead, text="🗑 Clear All", bg=CARD, fg=MUT, bd=0,
                  font=(FONT, 10), activebackground=CARD,
                  command=self.clear_done).pack(side="right")
        self.home_history = tk.Frame(hcard, bg=CARD)
        self.home_history.pack(fill="x", padx=14, pady=(2, 10))
        self._refresh_home_history()

    def _refresh_home_history(self):
        if not hasattr(self, "home_history"):
            return
        for child in self.home_history.winfo_children():
            child.destroy()
        done = [j for j in reversed(self.jobs) if j.status.startswith("শেষ")][:3]
        if not done:
            tk.Label(self.home_history, text="শেষ হওয়া ডাউনলোড এখানে দেখাবে।",
                     bg=CARD, fg=MUT, font=(FONT, 10)).pack(anchor="w", pady=8)
            return
        for job in done:
            row = tk.Frame(self.home_history, bg=CARD)
            row.pack(fill="x", pady=3)
            img = self._thumb_photo(job, 100, 48)
            if img is not None:
                lbl = tk.Label(row, image=img, bg=CARD, bd=0)
                lbl._img = img
                lbl.pack(side="left")
                lbl.bind("<Button-1>", lambda e, j=job: self.play_job(j))
            else:
                tk.Label(row, text="🎬", bg="#e8f2fd", font=(FONT, 13),
                         width=4).pack(side="left")
            tk.Label(row, text=job.title[:64], bg=CARD, fg=TXT, anchor="w",
                     font=(FONT, 11)).pack(side="left", padx=10)
            tk.Label(row, text=f"✅ Downloaded" + (f" • {job.size}" if job.size else ""),
                     bg=CARD, fg=MUT, font=(FONT, 10)).pack(side="left", padx=16)
            RBtn(row, 38, 30, "▶", lambda j=job: self.play_job(j), bg=CARD, fg=NAVY,
                 font=(FONT, 11), radius=7, border=LINE, parent_bg=CARD).pack(side="right", padx=4)
            RBtn(row, 38, 30, "📁", self.open_folder, bg=CARD, fg=NAVY,
                 font=(FONT, 11), radius=7, border=LINE, parent_bg=CARD).pack(side="right", padx=4)

    def _draw_banner(self, cv):
        w, h = cv.winfo_width(), 168
        if w < 50:
            return
        cv.delete("all")
        steps = max(2, w // 6)
        for i in range(steps):
            x = i * w / steps
            cv.create_rectangle(x, 0, x + w/steps + 1, h,
                                fill=_lerp("#a8dcff", "#eaf7ff", i/steps), outline="")
        cv.create_text(36, 58, anchor="w", text="Video", fill="#062a63",
                       font=(FONT, 46, "bold"))
        tmp = cv.create_text(0, -100, anchor="w", text="Video", font=(FONT, 46, "bold"))
        tw = cv.bbox(tmp)[2]; cv.delete(tmp)
        cv.create_text(36 + tw, 58, anchor="w", text="Namai", fill=BLUE,
                       font=(FONT, 46, "bold"))
        cv.create_text(38, 112, anchor="w",
                       text="The Ultimate Video Downloader for Windows",
                       fill=TXT, font=(FONT, 15, "bold italic"))
        cv.create_line(210, 140, 470, 130, fill=YELLOW, width=6, smooth=True,
                       capstyle="round")
        if w > 820:
            self._draw_laptop(cv, w-330, 18)
            for cx, cy, col, glyph, fs, ang in [(w-392, 108, "#1877f2", "f", 30, -8),
                                                (w-330, 42, "#ff0033", "▶", 20, 8),
                                                (w-52, 104, "#111111", "♪", 26, -6)]:
                import math
                r = 27; a = math.radians(ang)
                pts = []
                for dx, dy in [(-r, -r), (r, -r), (r, r), (-r, r)]:
                    pts += [cx + dx*math.cos(a) - dy*math.sin(a),
                            cy + dx*math.sin(a) + dy*math.cos(a)]
                cv.create_polygon(pts, fill=col, outline="white", width=2)
                cv.create_text(cx, cy, text=glyph, fill="white", font=(FONT, fs, "bold"))
            for dx, dy in [(0, 0), (16, 22)]:
                cv.create_line(w-96+dx, 34+dy, w-82+dx, 58+dy, fill=YELLOW,
                               width=6, capstyle="round")

    def _draw_laptop(self, cv, x, y):
        # screen (slight perspective) with sunset + play button
        cv.create_polygon(x+28, y+22, x+252, y, x+262, y+118, x+38, y+132,
                          fill="#16283f", outline="#0b1a2e", width=2)
        for i in range(24):
            t = i/24
            yy1 = y+10 + t*112; yy2 = y+30 + t*94
            cv.create_line(x+40+t*4, yy2, x+252-t*2, yy1, width=5,
                           fill=_lerp("#2b2a6e", "#ff7a3c", t) if t < .75
                           else _lerp("#ff7a3c", "#1c2f57", (t-.75)*4))
        cv.create_oval(x+96, y+52, x+126, y+82, fill="#ffd9a0", outline="")
        cv.create_polygon(x+42, y+118, x+110, y+78, x+168, y+112, x+216, y+84,
                          x+256, y+104, x+258, y+120, x+44, y+128,
                          fill="#26355e", outline="")
        cv.create_oval(x+128, y+46, x+178, y+96, fill="#101418", outline="")
        cv.create_polygon(x+146, y+58, x+146, y+84, x+166, y+71, fill="white", outline="")
        cv.create_polygon(x, y+140, x+38, y+132, x+262, y+118, x+288, y+134,
                          x+262, y+144, x+30, y+148, fill="#22344d", outline="#101c2c")

    # ---------- other pages ----------
    def _page_title(self, f, text, sub=""):
        tk.Label(f, text=text, bg=MAIN_BG, fg=TXT,
                 font=(FONT, 20, "bold")).pack(anchor="w", padx=26, pady=(24, 2))
        if sub:
            tk.Label(f, text=sub, bg=MAIN_BG, fg=MUT, font=(FONT, 10),
                     justify="left", wraplength=760).pack(anchor="w", padx=26)

    def _build_history(self, f):
        self._page_title(f, "🕘  Download History",
                         "এই সেশনে নামানো সব ফাইল। ফাইলগুলো Downloads\\VideoNamai ফোল্ডারে আছে।")
        btns = tk.Frame(f, bg=MAIN_BG); btns.pack(anchor="w", padx=26, pady=12)
        RBtn(btns, 170, 42, "📁 ফোল্ডার খুলুন", self.open_folder, bg=BLUE,
             radius=9).pack(side="left")
        RBtn(btns, 170, 42, "🗑 Clear All", self.clear_done, bg=CARD, fg=TXT,
             radius=9, border=LINE2).pack(side="left", padx=10)
        self.history_box = tk.Frame(f, bg=CARD, highlightbackground=LINE,
                                    highlightthickness=1)
        self.history_box.pack(fill="both", expand=True, padx=26, pady=(0, 20))

    def _refresh_history(self):
        for child in self.history_box.winfo_children():
            child.destroy()
        if not self.jobs:
            tk.Label(self.history_box, text="এখনো কিছু নামানো হয়নি।",
                     bg=CARD, fg=MUT, font=(FONT, 11)).pack(pady=30)
            return
        for job in reversed(self.jobs):
            row = tk.Frame(self.history_box, bg=CARD)
            row.pack(fill="x", padx=14, pady=5)
            mark = "✅" if job.status.startswith("শেষ") else \
                   "❌" if job.status.startswith("ভুল") else "⏳"
            img = self._thumb_photo(job, 100, 48)
            if img is not None:
                lbl = tk.Label(row, image=img, bg=CARD, bd=0)
                lbl._img = img
                lbl.pack(side="left", padx=(0, 4))
                lbl.bind("<Button-1>", lambda e, j=job: self.play_job(j))
            tk.Label(row, text=mark, bg=CARD, font=(FONT, 12)).pack(side="left")
            tk.Label(row, text=job.title[:80], bg=CARD, fg=TXT, anchor="w",
                     font=(FONT, 10, "bold")).pack(side="left", padx=8)
            if getattr(job, "filepath", "") and os.path.isfile(job.filepath):
                RBtn(row, 64, 30, "▶ Play", lambda j=job: self.play_job(j),
                     bg=CARD, fg=GREEN_D, font=(FONT, 9, "bold"), radius=7,
                     border=LINE, parent_bg=CARD).pack(side="right", padx=(8, 0))
            tk.Label(row, text=f"{job.status} · {job.size or site_of(job.url)}",
                     bg=CARD, fg=MUT, font=(FONT, 9)).pack(side="right")

    def _build_image(self, f):
        self._page_title(f, "🖼  Image Downloader",
                         "ছবির সরাসরি লিংক (.jpg / .png / .webp) দিলে ছবি নামবে। "
                         "পেজের লিংক দিলে পেজের মূল ছবি (og:image) নামবে, "
                         "YouTube লিংকে ভিডিওর thumbnail নামবে। "
                         "লগইন লাগে এমন পেজের ছবি নামবে না।")
        btns = tk.Frame(f, bg=MAIN_BG); btns.pack(anchor="w", padx=26, pady=16)
        RBtn(btns, 300, 50, "🖼  Image mode চালু করুন",
             lambda: (self.set_quality("image"), self.show_page("home")),
             bg=GREEN, radius=12).pack(side="left")

    def _build_settings(self, f):
        self._page_title(f, "⚙  Settings")
        card = tk.Frame(f, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="x", padx=26, pady=14)
        tk.Label(card, text="ডাউনলোড ফোল্ডার", bg=CARD, fg=TXT,
                 font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        row = tk.Frame(card, bg=CARD); row.pack(fill="x", padx=16, pady=(0, 12))
        tk.Entry(row, textvariable=self.outdir, font=(FONT, 10), bd=1,
                 relief="solid").pack(side="left", fill="x", expand=True, ipady=6)
        RBtn(row, 120, 40, "বদলান", self.choose_folder, bg=BLUE, radius=8,
             parent_bg=CARD).pack(side="left", padx=(10, 0))
        RBtn(row, 120, 40, "খুলুন", self.open_folder, bg=CARD, fg=TXT, radius=8,
             border=LINE2, parent_bg=CARD).pack(side="left", padx=(8, 0))
        tk.Label(card, text="ব্রাউজার লগইন / কুকি (সাধারণত বন্ধই ভালো)", bg=CARD,
                 fg=TXT, font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(6, 4))
        row2 = tk.Frame(card, bg=CARD); row2.pack(fill="x", padx=16, pady=(0, 14))
        menu = tk.OptionMenu(row2, self.browser_label, *self.browser_options.keys())
        menu.configure(bg=CARD, fg=TXT, font=(FONT, 10), highlightthickness=1)
        menu.pack(side="left")
        RBtn(row2, 190, 40, "🍪 cookies.txt আনুন", self.import_cookies, bg=BLUE,
             radius=8, parent_bg=CARD).pack(side="left", padx=10)
        RBtn(row2, 150, 40, "সংযোগ টেস্ট", self.run_test, bg=CARD, fg=TXT,
             radius=8, border=LINE2, parent_bg=CARD).pack(side="left")
        RBtn(row2, 110, 40, "Log খুলুন", self.open_log, bg=CARD, fg=TXT,
             radius=8, border=LINE2, parent_bg=CARD).pack(side="left", padx=10)

    def _build_about(self, f):
        self._page_title(f, "ⓘ  About VideoNamai")
        tk.Label(f, bg=MAIN_BG, fg=TXT, font=(FONT, 11), justify="left",
                 wraplength=760,
                 text=(f"VideoNamai v{VERSION} — Download • Watch • Enjoy\n\n"
                       "YouTube, Facebook, Instagram, TikTok, X, Vimeo সহ ১০০০+ সাইটের "
                       "ভিডিও ও ছবি নামানো যায়। Best / 1080p / 720p / 480p / MP3 / Image "
                       "কোয়ালিটি, একসাথে ২টা ডাউনলোড, pause/resume, bulk লিংক।\n\n"
                       "শুধু নিজের বা অনুমতি পাওয়া ভিডিও নামান।")).pack(
                           anchor="w", padx=26, pady=10)

    # ---------- actions ----------
    def set_quality(self, v):
        self.quality.set(v)
        for val, b in self.q_btns.items():
            if val == v:
                b.set_colors(BLUE, "white"); b.grad=("#1e90ff", "#0b5cff"); b._draw()
            else:
                b.set_colors(CARD, TXT, border=LINE2)

    def paste(self):
        try:
            self.url_text.insert("end", self.root.clipboard_get() + "\n")
            self.url_text.focus_set()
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

    def import_cookies(self):
        # auto: Downloads/Desktop-e cookies.txt thakle age seta
        cands=[os.path.join(os.path.expanduser("~"),"Downloads","cookies.txt"),os.path.join(os.path.expanduser("~"),"Desktop","cookies.txt")]
        src=next((c for c in cands if os.path.isfile(c)),None)
        if not src:
            src=filedialog.askopenfilename(title="cookies.txt বেছে নিন",filetypes=[("Cookies","*.txt"),("All","*.*")])
        if not src: return
        try:
            txt=open(src,encoding="utf-8",errors="ignore").read()
            if "youtube.com" not in txt and ".google.com" not in txt:
                messagebox.showwarning(APP_NAME,"এই ফাইলে YouTube কুকি পাওয়া যায়নি স্যার।"); return
            shutil.copyfile(src,cookies_file_path())
            self.browser_label.set("cookies.txt ফাইল")
            messagebox.showinfo(APP_NAME,"✅ cookies.txt নেওয়া হয়েছে। এখন Download চাপুন।")
        except Exception as e: messagebox.showerror(APP_NAME,str(e))

    def run_test(self):
        messagebox.showinfo(APP_NAME,"সংযোগ টেস্ট চলছে স্যার, একটু অপেক্ষা…")
        def work():
            txt=test_connection()
            self.root.after(0,lambda: messagebox.showinfo(APP_NAME+" — সংযোগ টেস্ট",txt[:1800]))
        threading.Thread(target=work,daemon=True).start()

    def open_log(self):
        log_line("log opened by user")
        p=LOG_PATH or os.path.join(default_download_dir(),"y-downloader-log.txt")
        try:
            if sys.platform.startswith("win"): os.startfile(p)
            elif sys.platform=="darwin": subprocess.Popen(["open",p])
            else: subprocess.Popen(["xdg-open",p])
        except Exception: messagebox.showinfo(APP_NAME,p)

    def play_job(self, job):
        """নামানো ফাইলটা ডিফল্ট প্লেয়ারে খোলে।"""
        path = getattr(job, "filepath", "")
        if path and os.path.isfile(path):
            try:
                if sys.platform.startswith("win"): os.startfile(path)
                elif sys.platform == "darwin": subprocess.Popen(["open", path])
                else: subprocess.Popen(["xdg-open", path])
                return
            except Exception:
                pass
        messagebox.showinfo(APP_NAME, "ফাইলটা পাওয়া যায়নি স্যার — ফোল্ডার খুলে দিচ্ছি।")
        self.open_folder()

    def _thumb_photo(self, job, w, h):
        """job.thumb_path থেকে w×h PhotoImage; না থাকলে None।
        PNG-টা 300×144 বানানো, তাই subsample-এই মাপ মেলে।"""
        path = getattr(job, "thumb_path", "")
        if not path or not os.path.isfile(path):
            return None
        cache = getattr(job, "_thumb_photos", None)
        if cache is None:
            cache = job._thumb_photos = {}
        key = (path, w, h)
        if key not in cache:
            try:
                img = tk.PhotoImage(file=path)
                fx = max(1, round(img.width() / w))
                fy = max(1, round(img.height() / h))
                if fx > 1 or fy > 1:
                    img = img.subsample(fx, fy)
                cache[key] = img
            except Exception:
                cache[key] = None
        return cache[key]

    def add_jobs(self):
        raw = self.url_text.get("1.0", "end").strip()
        urls = [u.strip() for u in raw.replace(",", "\n").splitlines() if u.strip()]
        if not urls:
            messagebox.showinfo(APP_NAME, "আগে লিংক paste করুন স্যার।")
            return
        if getattr(self, "empty", None) is not None and self.empty.winfo_exists():
            self.empty.destroy()
            self.empty = None
        for u in urls:
            job = DownloadJob(u, self.quality.get(), self.h264.get(),
                              self.playlist.get(), self.outdir.get(),
                              browser=self.browser_options.get(
                                  self.browser_label.get(), "none"))
            self.jobs.append(job)
            self._make_row(job)
            self.job_queue.put(job)
        self.url_text.delete("1.0", "end")
        self._update_counts()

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
        card = tk.Frame(self.list_frame, bg="#f7fbff",
                        highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="x", pady=4, padx=2)
        thumb = tk.Canvas(card, width=150, height=72,
                          bg=THUMB_COLORS[idx % len(THUMB_COLORS)],
                          highlightthickness=0)
        thumb.pack(side="left", padx=10, pady=8)
        thumb.create_polygon(66, 20, 66, 46, 90, 33, fill="white", outline="")
        thumb.create_text(75, 62, text=site_of(job.url).upper(), fill="white",
                          font=(FONT, 7, "bold"))
        mid = tk.Frame(card, bg="#f7fbff"); mid.pack(side="left", fill="both", expand=True, pady=8)
        title = tk.Label(mid, text=job.title, bg="#f7fbff", fg=TXT, anchor="w",
                         font=(FONT, 10, "bold"))
        title.pack(fill="x")
        info = tk.Label(mid, text=f"{site_of(job.url)} · অপেক্ষায়…", bg="#f7fbff", fg=MUT,
                        anchor="w", justify="left", wraplength=560,
                        font=(FONT, 9))
        info.pack(fill="x", pady=(1, 5))
        bar = GradientBar(mid); bar.configure(bg="#f7fbff"); bar.pack(fill="x", padx=(0, 12))
        right = tk.Frame(card, bg="#f7fbff"); right.pack(side="right", padx=10, pady=8)
        pill = Pill(right, "অপেক্ষায়", "#64748b"); pill.configure(bg="#f7fbff"); pill.pack()
        btns = tk.Frame(right, bg="#f7fbff"); btns.pack(pady=(7, 0))
        pause_btn = tk.Button(btns, text="⏸ Pause", bg=CARD, fg=TXT, bd=1,
                              relief="solid", font=(FONT, 9),
                              activebackground=SKY,
                              command=lambda j=job: self.toggle_pause(j))
        pause_btn.pack(side="left")
        play_btn = tk.Button(btns, text="▶ Play", bg=CARD, fg=GREEN_D, bd=1,
                             relief="solid", font=(FONT, 9, "bold"),
                             activebackground=SKY, state="disabled",
                             command=lambda j=job: self.play_job(j))
        play_btn.pack(side="left", padx=4)
        thumb.bind("<Button-1>", lambda e, j=job: self.play_job(j)
                   if getattr(j, "filepath", "") else None)
        tk.Button(btns, text="📁", bg=CARD, fg=TXT, bd=1, relief="solid",
                  font=(FONT, 9), activebackground=SKY,
                  command=self.open_folder).pack(side="left", padx=4)
        tk.Button(btns, text="✕ Cancel", bg=CARD, fg=RED, bd=1, relief="solid",
                  font=(FONT, 9), activebackground="#ffe3e3",
                  command=lambda j=job: self.cancel(j)).pack(side="left")
        job.row = {"frame": card, "title": title, "info": info,
                   "bar": bar, "pill": pill, "pause": pause_btn,
                   "thumb": thumb, "play": play_btn, "thumb_shown": ""}

    def refresh_row(self, job):
        if not job.row or not job.row["frame"].winfo_exists():
            return
        r = job.row
        if getattr(job, "thumb_path", "") and r.get("thumb_shown") != job.thumb_path:
            img = self._thumb_photo(job, 150, 72)
            if img is not None:
                cv = r["thumb"]
                cv.delete("all")
                cv.create_image(75, 36, image=img)
                cv._img = img  # GC থেকে বাঁচাতে reference ধরে রাখা
                cv.create_oval(62, 23, 88, 49, fill="#101418", outline="")
                cv.create_polygon(71, 30, 71, 42, 81, 36, fill="white", outline="")
                r["thumb_shown"] = job.thumb_path
        if "play" in r:
            r["play"].configure(
                state="normal" if getattr(job, "filepath", "")
                and os.path.isfile(job.filepath) else "disabled")
        r["title"].configure(text=job.title[:105])
        parts = [site_of(job.url)]
        if job.size: parts.append(job.size)
        if job.speed: parts.append("↓ " + job.speed)
        if job.eta: parts.append(job.eta)
        if job.error: parts.append(job.error[:240])
        r["info"].configure(text="  ·  ".join(parts))
        r["bar"].set(job.percent)
        st = job.status
        if st == "চলছে":
            r["pill"].set(f"চলছে {job.percent:.0f}%", BLUE)
            r["pause"].configure(text="⏸ Pause")
        elif st.startswith("শেষ"):
            r["pill"].set("শেষ ✅", GREEN_D); r["pause"].configure(text="▶ আবার")
        elif st == "থামানো":
            r["pill"].set("থামানো", AMBER); r["pause"].configure(text="▶ Resume")
        elif st.startswith("ভুল"):
            r["pill"].set("ভুল ❌", RED); r["pause"].configure(text="↻ আবার")
        elif st == "বাতিল":
            r["pill"].set("বাতিল", "#64748b")
        else:
            r["pill"].set("অপেক্ষায়", "#64748b")

    def toggle_pause(self, job):
        if job.status == "চলছে":
            job.pause_flag.set()
        elif job.status in ("থামানো", "ভুল ❌") or job.status.startswith("শেষ"):
            job.pause_flag.clear(); job.cancel_flag.clear()
            job.status = "অপেক্ষায়"; job.percent = 0.0
            self.refresh_row(job)
            self.job_queue.put(job)

    def cancel(self, job):
        job.cancel_flag.set()
        if job.status in ("অপেক্ষায়", "থামানো"):
            job.status = "বাতিল"; self.refresh_row(job)
        self._update_counts()

    def clear_done(self):
        for job in list(self.jobs):
            if job.status.startswith("শেষ") or job.status == "বাতিল":
                if job.row and job.row["frame"].winfo_exists():
                    job.row["frame"].destroy()
                self.jobs.remove(job)
        self._update_counts()
        if self.pages["history"].winfo_ismapped():
            self._refresh_history()

    def _update_counts(self):
        total = len(self.jobs)
        running = sum(1 for j in self.jobs if j.status == "চলছে")
        done = sum(1 for j in self.jobs if j.status.startswith("শেষ"))
        self.count_lbl.configure(
            text=f"সব {total} · চলছে {running} · শেষ {done}" if total else "")
        self._refresh_home_history()

    def _tick_stats(self):
        running = [j for j in self.jobs if j.status == "চলছে"]
        done = sum(1 for j in self.jobs if j.status.startswith("শেষ"))
        if running:
            speeds = " + ".join(j.speed for j in running if j.speed) or "…"
            self.stats.configure(
                text=f"Downloading… ↓ {speeds} · চলছে {len(running)} · শেষ {done}")
        else:
            self.stats.configure(text="Ready to Download")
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
