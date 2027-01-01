import os, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, render_template, request, send_file
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

app = Flask(__name__, template_folder=".")


@app.before_request
def require_password():
    password = os.getenv("APP_PASSWORD")
    auth = request.authorization
    if password and (not auth or auth.password != password):
        return Response("Password required", 401, {"WWW-Authenticate": "Basic"})


def download(url, mode, folder):
    opts = {
        "outtmpl": f"{folder}/%(title).80s [%(id)s].%(ext)s",
        "noplaylist": True,
        "max_filesize": 1024**3,
        "restrictfilenames": True,
        "format": "bv*+ba/b",
        "merge_output_format": "mp4",
    }
    if mode == "audio":
        opts["format"] = "ba/b"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}]
    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([url])
    except DownloadError as error:
        if mode == "audio":
            raise
        # Photo posts and galleries: try gallery-dl instead
        result = subprocess.run(
            [sys.executable, "-m", "gallery_dl", "-D", folder, "--range", "1-50", "--", url],
            timeout=300,
        )
        if result.returncode != 0:
            raise error


@app.get("/")
def home():
    return render_template("index.html")


@app.post("/download")
def handle():
    url = request.form.get("url", "").strip()
    mode = request.form.get("mode", "video")
    if urlparse(url).scheme not in ("http", "https"):
        return render_template("index.html", error="Paste a full link that starts with https://"), 400

    folder = tempfile.mkdtemp()
    try:
        download(url, mode, folder)
        files = [p for p in Path(folder).rglob("*") if p.is_file() and p.suffix != ".part"]
        if not files:
            raise RuntimeError("Nothing was downloaded. The file may be over 1 GB.")
        if len(files) == 1:
            path = files[0]
        else:
            path = Path(folder) / "media.zip"
            with zipfile.ZipFile(path, "w") as z:
                for f in files:
                    z.write(f, f.name)
        response = send_file(path, as_attachment=True)
        response.call_on_close(lambda: shutil.rmtree(folder, ignore_errors=True))
        return response
    except Exception as error:
        shutil.rmtree(folder, ignore_errors=True)
        return render_template("index.html", error=str(error)), 422


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
