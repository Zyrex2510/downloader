# Downloader

A Windows app that saves YouTube and Instagram videos, or only their music. Paste a link, press a quality, done.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screens/dark.png">
  <img src="docs/screens/light.png" alt="Downloader's window: the link box in the middle, the video in every quality below it, and the history on the right">
</picture>

<sub>The videos in the picture are open films by [Blender Studio](https://studio.blender.org/films/), CC BY.</sub>

**[Download Downloader.exe](../../releases/latest/download/Downloader.exe)** for Windows 10 and 11, 64-bit. One file of about 67 MB; nothing else has to be installed.

**[Try it in your browser first](https://downloader.zyrex.uz)**: the same interface, with sample videos.

[English](#first-start) · [Oʻzbekcha](#oʻzbekcha) · [Русский](#русский)

## First start

1. Open `Downloader.exe`. Windows shows **"Windows protected your PC"** the first time, because the app is not signed with a paid certificate. Press **More info**, then **Run anyway**.
2. The first start unpacks the app, which takes a few seconds. After that it opens right away.
3. Copy a link in YouTube or Instagram, press **Paste** in the app, and pick a quality.

Files go to your Downloads folder unless you choose another one in Settings.

## What it can do

- **Video** as MP4, in the qualities the site has, up to 4K and 8K. For a single video you see how large each file will be.
- **Music only**, as MP3 or M4A, with title and cover picture.
- **Only a part** of a video, exact to the second, in most cases without downloading the rest.
- **Playlists, posts with several videos, and several links at once**: tick what you want and save it in one go.
- **Subtitles** as SRT and the **cover picture** as JPG.
- **History** of your files and the links you opened, with search. Play a file, show it in its folder, or open its link again.
- **Pause and continue**, also after closing the app.
- Light and dark look, in English, Oʻzbekcha and Русский.

## Good to know

- Only save videos you are allowed to save. The videos belong to the people who made them.
- Private Instagram posts, and the ones Instagram hides from visitors, need your own account: Settings, **Sign in to Instagram**. You sign in on Instagram's own page, and the app never sees your password.
- Live streams and films with copy protection cannot be saved.
- Everything happens on your PC. The app talks only to the site your link belongs to, and once a day to [pypi.org](https://pypi.org/project/yt-dlp/) to look for a newer download engine, because YouTube changes often. The web view of Windows, which shows the page, asks Microsoft for its own settings when it starts.
- To remove the app, delete `Downloader.exe` and the folder `%LOCALAPPDATA%\Downloader`. Your saved files stay.

If a link does not work, please [open an issue](../../issues) with the link and the message you saw.

## Oʻzbekcha

YouTube va Instagramdan videoni yoki faqat musiqasini saqlaydigan Windows dasturi. [Downloader.exe faylini yuklab oling](../../releases/latest/download/Downloader.exe) va oching. Boshqa hech narsa oʻrnatish shart emas.

Birinchi marta ochganda Windows "Windows protected your PC" degan oynani koʻrsatadi: **More info**, keyin **Run anyway** tugmasini bosing. Dastur Windows tilida ochiladi, uni **Sozlamalar → Til** (Settings → Language) boʻlimida oʻzgartirasiz.

## Русский

Программа для Windows, которая сохраняет видео с YouTube и Instagram или только музыку из них. [Скачайте Downloader.exe](../../releases/latest/download/Downloader.exe) и откройте. Больше ничего устанавливать не нужно.

При первом запуске Windows покажет окно «Система Windows защитила ваш компьютер»: нажмите **Подробнее**, затем **Выполнить в любом случае**. Программа открывается на языке Windows, сменить его можно в разделе **Настройки → Язык** (Settings → Language).

## How it works

`Downloader.exe` carries everything it needs. On the first start it unpacks itself to `%LOCALAPPDATA%\Downloader`, then opens a window (Microsoft Edge WebView2, part of Windows) that shows a page from a small web server on your own PC. Nobody else can reach that server: it listens only on `127.0.0.1` and wants a new secret key on every start.

- `program/` is the server and the download engine, in Python. It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) to find and fetch videos and [FFmpeg](https://ffmpeg.org) to put them together.
- `program/ui/` is the interface, in plain HTML, CSS and JavaScript.
- `window/` is the window around it, in C#, with the compiler that is part of Windows.
- `build/` turns all of it into one exe.
- `site/` is the home page, [downloader.zyrex.uz](https://downloader.zyrex.uz). It runs the same `program/ui/` with sample videos: `python site\build.py` makes it.

## Building

You need 64-bit Windows with [Python 3.14](https://www.python.org/downloads/) from python.org. Everything else is downloaded in a fixed version and checked.

```powershell
python build\build.py --out Downloader.exe
```

To work on the program without building it, put `ffmpeg.exe` and `node.exe` into a folder named `tools` next to `program`. The second line starts it and prints the address to open in a browser, the third one runs the tests:

```powershell
pip install "yt-dlp[default]"
python program\app.py --dev --data data
python -m unittest
```

To publish a new version, change the number in `program/app.py` and `window/Program.cs` and push a tag such as `v2.1`. GitHub then builds the exe, tries it on three kinds of Windows, and prepares a draft of the release.

## License

The code is under the [MIT license](LICENSE). The exe also contains FFmpeg, Python, Node.js, yt-dlp and other open-source programs, each under its own license; [THIRD-PARTY.md](THIRD-PARTY.md) lists them with links to their source code. As a whole, the exe is under the GNU GPL version 3.

<img src="docs/made-by-zyrex.svg" alt="Made by Zyrex" height="40">
