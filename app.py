from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List, Optional
import subprocess, os, uuid, json, glob, re

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("clips", exist_ok=True)
app.mount("/clips", StaticFiles(directory="clips"), name="clips")

@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok"}

class AnalyzeRequest(BaseModel):
    video_url: str
    clip_length: int = 30
    num_clips: int = 3
    mode: str = "Podcast"

class ClipItem(BaseModel):
    id: str
    start_time: float
    end_time: float
    hook_headline: Optional[str] = ""

class RenderRequest(BaseModel):
    video_url: str
    clips: List[ClipItem]

def parse_vtt(vtt_text: str):
    segments = []
    blocks = vtt_text.strip().split("\n\n")
    time_re = re.compile(r"(\d+):(\d+):(\d+\.\d+)\s*-->\s*(\d+):(\d+):(\d+\.\d+)")
    for b in blocks:
        lines = [l.strip() for l in b.splitlines() if l.strip()]
        for i, line in enumerate(lines):
            m = time_re.search(line)
            if m:
                start = int(m.group(1))*3600 + int(m.group(2))*60 + float(m.group(3))
                end = int(m.group(4))*3600 + int(m.group(5))*60 + float(m.group(6))
                text = re.sub(r"<[^>]+>", "", " ".join(lines[i+1:])).strip()
                if text and (not segments or segments[-1]["text"] != text):
                    segments.append({"start": round(start, 2), "end": round(end, 2), "text": text})
                break
    return segments

YT_ARGS = ["--no-warnings", "--extractor-args", "youtube:player_client=android,web"]

@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    job_id = str(uuid.uuid4())[:8]
    out_tmpl = f"clips/{job_id}"
    cmd = [
        "yt-dlp", *YT_ARGS,
        "--skip-download", "--write-auto-sub", "--write-sub",
        "--sub-lang", "en", "--sub-format", "vtt",
        "--print-json", "-o", out_tmpl, req.video_url
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise HTTPException(status_code=400, detail=f"yt-dlp error: {res.stderr[-300:]}")

    info = {}
    for line in res.stdout.splitlines():
        if line.startswith("{"):
            info = json.loads(line)
            break

    vtt_files = glob.glob(f"{out_tmpl}*.vtt")
    segments = []
    if vtt_files:
        with open(vtt_files[0], "r", encoding="utf-8", errors="ignore") as f:
            segments = parse_vtt(f.read())
        for vf in vtt_files:
            os.remove(vf)

    full_transcript = " ".join(s["text"] for s in segments)
    return {
        "video_title": info.get("title", "Untitled Video"),
        "duration": info.get("duration", 0),
        "transcript": full_transcript,
        "segments": segments
    }

@app.post("/render")
def render(req: RenderRequest, request: Request):
    base_url = str(request.base_url).rstrip("/").replace("http://", "https://")
    rendered_clips = []

    for c in req.clips:
        job_id = str(uuid.uuid4())[:8]
        raw_video = f"clips/raw_{job_id}.mp4"
        out_video = f"clips/short_{job_id}.mp4"

        dl_cmd = [
            "yt-dlp", *YT_ARGS,
            "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "--download-sections", f"*{c.start_time}-{c.end_time}",
            "-o", raw_video, req.video_url
        ]
        res = subprocess.run(dl_cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise HTTPException(status_code=400, detail=f"Render download error: {res.stderr[-300:]}")

        ff_cmd = [
            "ffmpeg", "-y", "-i", raw_video,
            "-vf", "crop=ih*9/16:ih,scale=1080:1920",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", out_video
        ]
        subprocess.run(ff_cmd, check=True)
        if os.path.exists(raw_video):
            os.remove(raw_video)

        rendered_clips.append({
            "id": c.id,
            "mp4_url": f"{base_url}/clips/short_{job_id}.mp4"
        })

    return {"clips": rendered_clips}
