# Y Downloader — Windows অ্যাপ

ডার্ক বাংলা UI, Video + Torrent ট্যাব, bulk queue, pause/resume।
ইঞ্জিন: **yt-dlp** (YouTube, Facebook, Instagram, TikTok, X, Vimeo + ১০০০+ সাইট)।
ডাউনলোড হয় আপনার নিজের কম্পিউটারের ইন্টারনেটে — তাই সার্ভারের মতো ব্লক খায় না।

## কী কী আছে
- লিংক paste → Download (অনেক লিংক হলে প্রতি লাইনে একটা, একসাথে ২টা চলবে, বাকি লাইনে)
- Quality: Best / 1080p / 720p / 480p / MP3
- এডিটিং-উপযোগী H.264 অপশন (Premiere/After Effects-এ সরাসরি চলবে)
- পুরো playlist অপশন
- Progress bar, speed, বাকি সময়, Pause/Resume (থামানো জায়গা থেকে আবার শুরু), বাতিল
- ফাইল যাবে: `Downloads\Y Downloader` ফোল্ডারে (⚙️ দিয়ে বদলানো যায়)
- Torrent ট্যাব: magnet link (libtorrent ইনস্টল থাকলে)

## চালানোর উপায় (২টা)

### উপায় ১ — সরাসরি চালান (সহজ)
1. এই ফোল্ডারের **`run.bat`** ডাবল-ক্লিক করুন। ব্যস!
   Python না থাকলে run.bat নিজেই (winget দিয়ে) ইনস্টল করে নেবে।
   winget না থাকলে https://www.python.org/downloads/ থেকে ইনস্টল করুন
   (ইনস্টলের সময় **"Add python.exe to PATH"** টিক দিন), তারপর আবার run.bat চালান।

### উপায় ২ — আসল .exe বানান (একবার, তারপর Python ছাড়াই চলবে)
1. Python ইনস্টল থাকতে হবে (উপরে যেমন বলা)
2. **`build.bat`** ডাবল-ক্লিক করুন, ৩-৫ মিনিট অপেক্ষা
3. তৈরি হবে: **`dist\Y Downloader.exe`** — এই এক ফাইল যেকোনো Windows PC-তে চলবে

> কেন .exe সরাসরি দেওয়া হয়নি? Muse-এর কম্পিউটার Linux — PyInstaller দিয়ে
> Linux থেকে Windows .exe বানানো যায় না। তাই build.bat দিয়ে আপনার
> Windows-এই এক ক্লিকে বানিয়ে নেওয়ার ব্যবস্থা দেওয়া হয়েছে।
> বিকল্প: এই ফোল্ডার GitHub-এ তুললে `.github/workflows/build-windows.yml`
> নিজে নিজে Windows সার্ভারে .exe বানিয়ে দেবে (Actions ট্যাব থেকে ডাউনলোড)।

## Torrent চালু করতে (ঐচ্ছিক)
```
pip install libtorrent
```
তারপর অ্যাপ আবার খুলুন।

## সমস্যা হলে
- **YouTube আটকালে:** yt-dlp আপডেট করুন — `pip install -U yt-dlp`
  (run.bat প্রতিবার নিজেই আপডেট করে নেয়)
- **Windows Defender সতর্কতা:** নিজে বানানো .exe-তে "More info → Run anyway" দিন
- শুধু নিজের/অনুমতি আছে এমন কনটেন্ট ডাউনলোড করুন

## v1.1 — "Remote end closed" ফিক্স
- একবারেই তথ্য+ডাউনলোড (আগে দুইবার YouTube-কে ডাকত — সংযোগ কাটার সুযোগ দ্বিগুণ ছিল)
- অটো আবার চেষ্টা ৩ বার, প্রতিবার আলাদা player client কৌশলে
- IPv4 জোর করে, socket timeout, বেশি retries, Chrome-এর মতো TLS (curl_cffi)
- Deno JS runtime .exe-র ভেতরে বান্ডল (GitHub বিল্ডে)
- 🍪 ব্রাউজার লগইন অপশন: YouTube আটকালে Chrome/Edge/Firefox বেছে নিন
  (Chrome বাছলে Chrome পুরো বন্ধ রাখুন, না হলে কুকি পড়া যায় না)
- ভুল হলে বাংলায় কারণ + করণীয় দেখাবে


## v1.2
- Edge cookies default, cookies.txt import button (auto from Downloads/Desktop), connection test + diagnostic log buttons.
- 5 strategies: mweb+PO-token, web_safari/visionos, tv/android_vr, default, mweb; proxy-env bypass + Connection: close on retries.
- GitHub build bundles bgutil-ytdlp-pot-provider 2.0.2 script + Deno inside exe (PO token per video).
- If still Remote end closed: run connection test, turn off VPN/proxy, allow app in antivirus HTTPS/SSL scanning, send log file.

## v1.3
- ব্রাউজার লগইনের ডিফল্ট এখন **বন্ধ (কুকি নয়)** — Chrome/Edge-এর কুকি Windows-এর app-bound encryption-এ আটকে যেত, সেটাই ডাউনলোড আটকানোর একটা কারণ ছিল।
- কুকি পড়তে গিয়ে DPAPI/decrypt ভুল হলে অ্যাপ নিজে কুকি ছাড়া আবার চেষ্টা করে।
- মাঝপথে সংযোগ কাটলে 10MB chunk + ধীরে ধীরে retry; Windows-নিরাপদ ফাইলের নাম; cache অ্যাপের নিজের ফোল্ডারে।
- বট-চেক এলে শুধু cookies.txt ফাইল ব্যবহার করুন।
