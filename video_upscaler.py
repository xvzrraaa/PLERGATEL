import os
import cv2
import uuid
import shutil
import numpy as np
import subprocess
from pathlib import Path
from realesrgan_ncnn_py import Realesrgan

# Cek keberadaan binary portable rife-ncnn-vulkan.exe
RIFE_EXE_PATH = Path("rife-bin/rife-ncnn-vulkan.exe")
HAS_RIFE_EXE = RIFE_EXE_PATH.exists()


def _build_ffmpeg_cmd(target_w: int, target_height: int, out_fps: float, input_video: str, output_video: str, use_amf: bool = True):
    if use_amf:
        video_codec_args = [
            "-c:v", "h264_amf",
            "-quality", "quality",
            "-b:v", "18M",
        ]
    else:
        video_codec_args = [
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "17",
        ]

    return [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{target_w}x{target_height}",
        "-r", str(out_fps),
        "-i", "-",
        "-i", input_video,
        "-map", "0:v:0",
        "-map", "1:a?",
        *video_codec_args,
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        output_video
    ]


def _interpolate_opencv_dis(frame1: np.ndarray, frame2: np.ndarray, num_between: int) -> list:
    """Fallback Optical Flow berbasis CPU (DIS) jika rife-ncnn-vulkan.exe belum tersedia."""
    gray1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY)
    gray2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    flow_fwd = dis.calc(gray1, gray2, None)
    flow_bwd = dis.calc(gray2, gray1, None)

    h, w = gray1.shape
    grid_y, grid_x = np.mgrid[0:h, 0:w].astype(np.float32)

    results = []
    for i in range(1, num_between + 1):
        alpha = i / (num_between + 1)
        map_x1 = grid_x - alpha * flow_fwd[..., 0]
        map_y1 = grid_y - alpha * flow_fwd[..., 1]
        map_x2 = grid_x - (1.0 - alpha) * flow_bwd[..., 0]
        map_y2 = grid_y - (1.0 - alpha) * flow_bwd[..., 1]

        warped1 = cv2.remap(frame1, map_x1, map_y1, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        warped2 = cv2.remap(frame2, map_x2, map_y2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        blended = cv2.addWeighted(warped1, 1.0 - alpha, warped2, alpha, 0)
        results.append(blended)
    return results


def _run_rife_cli_batch(
    input_video: str,
    output_video: str,
    fps_multiplier: int,
    orig_fps: float,
    total_frames: int,
    rife_threads: str = "1:1:1",
    rife_uhd: bool = True,
    progress_callback=None
):
    """Menjalankan rife-ncnn-vulkan.exe secara native dengan menjaga resolusi asli output."""
    if not RIFE_EXE_PATH.exists():
        raise RuntimeError(
            "File 'rife-bin/rife-ncnn-vulkan.exe' belum ditemukan! "
            "Ekstrak rilis rife-ncnn-vulkan-windows ke folder 'rife-bin', "
            "atau pilih 'OpenCV DIS Optical Flow' pada dropdown Model Optical Flow."
        )

    # Baca dimensi asli video input
    cap_info = cv2.VideoCapture(input_video)
    orig_w = int(cap_info.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_h = int(cap_info.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap_info.release()

    work_dir = Path(f"temp_uploads/rife_{uuid.uuid4().hex}")
    in_frames_dir = work_dir / "in_frames"
    out_frames_dir = work_dir / "out_frames"
    in_frames_dir.mkdir(parents=True, exist_ok=True)
    out_frames_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Ekstrak seluruh frame memakai FFmpeg multi-thread (0% -> 20%)
        if progress_callback:
            progress_callback(5, 100)

        extract_cmd = ["ffmpeg", "-y", "-i", input_video]

        # Hanya pada preset Low (1:1:1 + UHD) dan input > 1080p, batasi buffer kerja ke 1080p agar iGPU 4GB tidak OOM
        downscaled_for_vram = False
        if rife_threads == "1:1:1" and rife_uhd and orig_h > 1080:
            extract_cmd.extend(["-vf", "scale=-2:1080"])
            downscaled_for_vram = True

        extract_cmd.extend([
            "-qscale:v", "2",
            str(in_frames_dir / "%08d.jpg")
        ])

        ext_res = subprocess.run(extract_cmd, capture_output=True, text=True)
        if ext_res.returncode != 0:
            raise RuntimeError(f"Gagal mengekstrak frame video:\n{ext_res.stderr[-300:]}")

        extracted_count = len(list(in_frames_dir.glob("*.jpg")))
        if extracted_count == 0:
            raise RuntimeError("Tidak ada frame yang berhasil diekstrak.")

        if progress_callback:
            progress_callback(20, 100)

        target_frame_count = extracted_count * fps_multiplier

        # 2. Susun perintah RIFE Vulkan GPU
        rife_cmd = [
            str(RIFE_EXE_PATH.resolve()),
            "-i", str(in_frames_dir.resolve()),
            "-o", str(out_frames_dir.resolve()),
            "-n", str(target_frame_count),
            "-m", "rife-v4.6",
            "-g", "0",
            "-j", rife_threads,
            "-f", "%08d.jpg"
        ]
        if rife_uhd:
            rife_cmd.append("-u")

        proc = subprocess.Popen(rife_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        while proc.poll() is None:
            done_files = len(list(out_frames_dir.glob("*.jpg")))
            if progress_callback and target_frame_count > 0:
                pct = 20 + int(min(1.0, done_files / target_frame_count) * 65)
                progress_callback(pct, 100)
            cv2.waitKey(250)

        if proc.returncode != 0:
            err_msg = proc.stderr.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"RIFE Vulkan error:\n{err_msg[-400:]}")

        # 3. Gabungkan frame hasil RIFE + audio asli & kembalikan ke resolusi asli jika sempat di-scale (85% -> 100%)
        if progress_callback:
            progress_callback(88, 100)

        out_fps = orig_fps * fps_multiplier
        ffmpeg_merge = [
            "ffmpeg", "-y",
            "-framerate", str(out_fps),
            "-i", str(out_frames_dir / "%08d.jpg"),
            "-i", input_video,
            "-map", "0:v:0",
            "-map", "1:a?",
        ]

        if downscaled_for_vram and orig_w > 0 and orig_h > 0:
            ffmpeg_merge.extend(["-vf", f"scale={orig_w}:{orig_h}:flags=lanczos"])

        ffmpeg_merge.extend([
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "16",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            output_video
        ])

        res = subprocess.run(ffmpeg_merge, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg gagal menggabungkan frame RIFE:\n{res.stderr[-400:]}")

        if progress_callback:
            progress_callback(100, 100)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def upscale_video(
    input_video: str,
    output_video: str,
    target_height: int = 1080,
    upscale_model_id: int = 2,
    fps_multiplier: int = 1,
    interp_engine: str = "rife",
    tilesize: int = 256,
    rife_threads: str = "1:1:1",
    rife_uhd: bool = True,
    progress_callback=None
):
    cap = cv2.VideoCapture(input_video)
    if not cap.isOpened():
        raise RuntimeError("Gagal membuka file video.")

    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    orig_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()

    # Jika mode khusus Smoothing FPS (target_height == 0) dan rife-ncnn-vulkan.exe tersedia
    if target_height == 0 and fps_multiplier > 1 and interp_engine == "rife":
        if HAS_RIFE_EXE:
            _run_rife_cli_batch(
                input_video, output_video, fps_multiplier, orig_fps, total_frames,
                rife_threads=rife_threads, rife_uhd=rife_uhd, progress_callback=progress_callback
            )
            return
        else:
            print("[!] rife-bin/rife-ncnn-vulkan.exe tidak ditemukan, beralih ke OpenCV DIS Optical Flow.")

    # Pipeline Frame-by-Frame (Upscale Resolusi / Fallback DIS Optical Flow)
    cap = cv2.VideoCapture(input_video)
    if target_height > 0:
        aspect_ratio = orig_w / orig_h
        target_w = int(round(target_height * aspect_ratio))
        if target_w % 2 != 0:
            target_w += 1
        out_h = target_height
    else:
        target_w = orig_w if orig_w % 2 == 0 else orig_w + 1
        out_h = orig_h if orig_h % 2 == 0 else orig_h + 1

    out_fps = orig_fps * fps_multiplier
    upscaler = Realesrgan(gpuid=0, model=upscale_model_id, tilesize=tilesize, tta_mode=False) if target_height > 0 else None

    def process_single_frame(raw_frame: np.ndarray) -> np.ndarray:
        if upscaler is not None:
            res = upscaler.process_cv2(raw_frame)
            if res.shape[0] != out_h or res.shape[1] != target_w:
                res = cv2.resize(res, (target_w, out_h), interpolation=cv2.INTER_AREA)
            return res
        if raw_frame.shape[0] != out_h or raw_frame.shape[1] != target_w:
            return cv2.resize(raw_frame, (target_w, out_h), interpolation=cv2.INTER_AREA)
        return raw_frame

    for use_amf in [True, False]:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        log_file = open("ffmpeg_render.log", "w", encoding="utf-8")
        ffmpeg_cmd = _build_ffmpeg_cmd(target_w, out_h, out_fps, input_video, output_video, use_amf=use_amf)

        process = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_file)
        frame_idx = 0
        failed_early = False
        prev_processed = None

        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    break

                curr_processed = process_single_frame(frame)
                try:
                    if prev_processed is not None and fps_multiplier > 1:
                        mid_frames = _interpolate_opencv_dis(prev_processed, curr_processed, fps_multiplier - 1)
                        for mf in mid_frames:
                            process.stdin.write(mf.tobytes())

                    process.stdin.write(curr_processed.tobytes())
                    process.stdin.flush()
                except (BrokenPipeError, OSError):
                    failed_early = True
                    break

                prev_processed = curr_processed
                frame_idx += 1
                if progress_callback and total_frames > 0:
                    progress_callback(frame_idx, total_frames)
        finally:
            if process.stdin:
                try:
                    process.stdin.close()
                except Exception:
                    pass
            return_code = process.wait()
            log_file.close()

        if not failed_early and return_code == 0:
            cap.release()
            return

        if not use_amf:
            cap.release()
            with open("ffmpeg_render.log", "r", encoding="utf-8", errors="ignore") as f:
                err_detail = f.read()[-500:]
            raise RuntimeError(f"FFmpeg gagal merender video. Detail log:\n{err_detail}")