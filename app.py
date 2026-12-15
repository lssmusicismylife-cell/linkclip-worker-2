from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import subprocess, os, uuid

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

os.makedirs("clips", exist_ok=True)
app.mount("/clips", StaticFiles(directory="clips"), name="clips")

@app.get("/")
def health():
    return {"status": "LinkClip Worker is running"}

class AnalyzeRequest(BaseModel):
    video_url: str
    clip_length: int = 30
    num_clips: int = 3
    mode: str = "Podcast"

class RenderRequest(BaseModel):
    video_url: str
    start_time: float
    end_time: float
    headline: str = ""

@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    job_id = str(uuid.uuid4())[:8]
    audio_path = f"clips/{job_id}.mp3"
    cmd = ["yt-dlp", "--no-warnings", "-x", "--audio-format", "mp3", "-o", audio_path, req.video_url]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise HTTPException(status_code=400, detail=f"yt-dlp error: {res.stderr[-300:]}")
    return {"job_id": job_id, "audio_url": f"/clips/{job_id}.mp3"}

@app.post("/render")
def render(req: RenderRequest):
    job_id = str(uuid.uuid4())[:8]
    raw_video = f"clips/raw_{job_id}.mp4"
    out_video = f"clips/short_{job_id}.mp4"
    dl_cmd = [
        "yt-dlp", "--no-warnings", "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]",
        "--download-sections", f"*{req.start_time}-{req.end_time}",
        "-o", raw_video, req.video_url
    ]
    res = subprocess.run(dl_cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise HTTPException(status_code=400, detail=f"Download error: {res.stderr[-300:]}")
    ff_cmd = [
        "ffmpeg", "-y", "-i", raw_video,
        "-vf", "crop=ih*9/16:ih,scale=1080:1920",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", out_video
    ]
    subprocess.run(ff_cmd, check=True)
    os.remove(raw_video)
    return {"clip_url": f"/clips/short_{job_id}.mp4"}
