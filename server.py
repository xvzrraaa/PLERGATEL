import os
import uuid
import shutil
import cv2
import numpy as np
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from realesrgan_ncnn_py import Realesrgan
from video_upscaler import upscale_video
from media_tools import inspect_media, transcribe_media

app = FastAPI(
    title="Zera Tools — AI Multimedia Suite",
    description="Offline AI Photo, Video & Audio Processing Workstation by Sezera",
    version="1.0.0"
)

os.makedirs("static", exist_ok=True)
os.makedirs("result", exist_ok=True)
os.makedirs("temp_uploads", exist_ok=True)

app.mount("/result", StaticFiles(directory="result"), name="result")

video_jobs = {}


# 1. ENDPOINT UPSCALE FOTO
@app.post("/api/upscale-image")
async def upscale_image_endpoint(
    file: UploadFile = File(...),
    scale: int = Form(4),
    model_id: int = Form(0),
    tilesize: int = Form(256),
    output_dir: str = Form("result")
):
    try:
        target_dir = Path(output_dir.strip() or "result")
        target_dir.mkdir(parents=True, exist_ok=True)

        contents = await file.read()
        nparr = np.frombuffer(contents, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            return JSONResponse(status_code=400, content={"error": "File gambar tidak valid."})

        upscaler = Realesrgan(gpuid=0, model=model_id, tilesize=tilesize, tta_mode=False)
        out_img = upscaler.process_cv2(img)

        if scale == 2:
            h, w = img.shape[:2]
            out_img = cv2.resize(out_img, (w * 2, h * 2), interpolation=cv2.INTER_AREA)

        filename_stem = Path(file.filename).stem
        out_filename = f"{filename_stem}_{scale}x.png"
        out_path = target_dir / out_filename
        cv2.imwrite(str(out_path), out_img)

        return {
            "status": "success",
            "saved_path": str(out_path.resolve()),
            "preview_url": f"/result/{out_filename}" if target_dir.name == "result" else None
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# 2 & 3. ENDPOINT UPSCALE VIDEO & SMOOTHING FPS
def run_video_task(
    job_id: str,
    temp_input: str,
    out_path: str,
    target_height: int,
    upscale_model_id: int,
    fps_multiplier: int,
    interp_engine: str,
    tilesize: int,
    rife_threads: str,
    rife_uhd: bool,
    is_default_dir: bool,
    out_filename: str
):
    try:
        def on_progress(current, total):
            video_jobs[job_id]["current"] = current
            video_jobs[job_id]["total"] = total
            video_jobs[job_id]["percent"] = round((current / total) * 100, 1)

        upscale_video(
            input_video=temp_input,
            output_video=out_path,
            target_height=target_height,
            upscale_model_id=upscale_model_id,
            fps_multiplier=fps_multiplier,
            interp_engine=interp_engine,
            tilesize=tilesize,
            rife_threads=rife_threads,
            rife_uhd=rife_uhd,
            progress_callback=on_progress
        )

        video_jobs[job_id]["status"] = "done"
        video_jobs[job_id]["saved_path"] = str(Path(out_path).resolve())
        video_jobs[job_id]["preview_url"] = f"/result/{out_filename}" if is_default_dir else None
    except Exception as e:
        video_jobs[job_id]["status"] = "error"
        video_jobs[job_id]["error"] = str(e)
    finally:
        if os.path.exists(temp_input):
            os.remove(temp_input)


@app.post("/api/process-video")
async def process_video_endpoint(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    target_height: int = Form(0),
    upscale_model_id: int = Form(2),
    fps_multiplier: int = Form(1),
    interp_engine: str = Form("rife"),
    tilesize: int = Form(256),
    rife_threads: str = Form("1:1:1"),
    rife_uhd: bool = Form(True),
    output_dir: str = Form("result")
):
    target_dir = Path(output_dir.strip() or "result")
    target_dir.mkdir(parents=True, exist_ok=True)

    job_id = str(uuid.uuid4())
    ext = Path(file.filename).suffix or ".mp4"
    temp_input = f"temp_uploads/{job_id}{ext}"

    with open(temp_input, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    filename_stem = Path(file.filename).stem
    tag = f"{target_height}p" if target_height > 0 else f"smooth_{fps_multiplier}xFPS"
    out_filename = f"{filename_stem}_{tag}.mp4"
    out_path = str(target_dir / out_filename)

    video_jobs[job_id] = {"status": "processing", "current": 0, "total": 0, "percent": 0}

    background_tasks.add_task(
        run_video_task,
        job_id, temp_input, out_path, target_height,
        upscale_model_id, fps_multiplier, interp_engine,
        tilesize, rife_threads, rife_uhd, target_dir.name == "result", out_filename
    )

    return {"job_id": job_id}


@app.get("/api/video-status/{job_id}")
async def video_status(job_id: str):
    job = video_jobs.get(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"error": "Job tidak ditemukan"})
    return job


# 4. ENDPOINT TRANSCRIBE VIDEO / AUDIO
@app.post("/api/transcribe")
async def transcribe_endpoint(
    file: UploadFile = File(...),
    model_size: str = Form("base"),
    language: str = Form("auto"),
    output_dir: str = Form("result")
):
    job_id = str(uuid.uuid4())
    ext = Path(file.filename).suffix or ".mp4"
    temp_input = f"temp_uploads/{job_id}{ext}"

    try:
        with open(temp_input, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        orig_stem = Path(file.filename).stem
        result = transcribe_media(temp_input, model_size=model_size, language=language, out_dir=output_dir, orig_stem=orig_stem)
        return result
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        if os.path.exists(temp_input):
            os.remove(temp_input)


# 5. ENDPOINT DETAIL VIDEO (MEDIA INSPECTOR)
@app.post("/api/inspect-media")
async def inspect_media_endpoint(file: UploadFile = File(...)):
    job_id = str(uuid.uuid4())
    ext = Path(file.filename).suffix or ".mp4"
    temp_input = f"temp_uploads/{job_id}{ext}"

    try:
        with open(temp_input, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        info = inspect_media(temp_input)
        # Ganti nama file sementara dengan nama file asli
        info["general"]["Nama File"] = file.filename
        return info
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        if os.path.exists(temp_input):
            os.remove(temp_input)


app.mount("/", StaticFiles(directory="static", html=True), name="static")