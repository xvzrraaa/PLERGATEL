import os
import json
import subprocess
from pathlib import Path

try:
    from faster_whisper import WhisperModel
    HAS_WHISPER = True
except ImportError:
    HAS_WHISPER = False

_whisper_cache = {}


def inspect_media(file_path: str) -> dict:
    """Mengambil seluruh detail teknis video/audio menggunakan ffprobe."""
    cmd = [
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        file_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError("Gagal membaca metadata file. Pastikan ffprobe terpasang di PATH.")

    raw_data = json.loads(result.stdout)
    fmt = raw_data.get("format", {})
    streams = raw_data.get("streams", [])

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fps_val = "N/A"
    if video_stream and "r_frame_rate" in video_stream:
        num, den = map(int, video_stream["r_frame_rate"].split("/"))
        if den > 0:
            fps_val = f"{round(num / den, 3)} fps ({video_stream['r_frame_rate']})"

    duration_sec = float(fmt.get("duration", 0))
    size_mb = round(int(fmt.get("size", 0)) / (1024 * 1024), 2)
    overall_bitrate = round(int(fmt.get("bit_rate", 0)) / 1000, 1)

    return {
        "general": {
            "Nama File": Path(file_path).name,
            "Format Container": fmt.get("format_long_name", fmt.get("format_name", "N/A")),
            "Ukuran File": f"{size_mb} MB",
            "Durasi": f"{round(duration_sec, 2)} detik ({int(duration_sec // 60)}m {int(duration_sec % 60)}s)",
            "Total Bitrate": f"{overall_bitrate} kbps"
        },
        "video": {
            "Codec": f"{video_stream.get('codec_long_name', 'N/A')} ({video_stream.get('codec_name', '')})" if video_stream else "Tidak ada",
            "Resolusi": f"{video_stream.get('width')} x {video_stream.get('height')}" if video_stream else "N/A",
            "Aspect Ratio": video_stream.get("display_aspect_ratio", "N/A") if video_stream else "N/A",
            "Frame Rate (FPS)": fps_val,
            "Total Frame": video_stream.get("nb_frames", "N/A") if video_stream else "N/A",
            "Pixel Format / Bit Depth": f"{video_stream.get('pix_fmt', 'N/A')} ({video_stream.get('bits_per_raw_sample', '8')} bit)" if video_stream else "N/A",
            "Color Space": video_stream.get("color_space", "N/A") if video_stream else "N/A",
            "Video Bitrate": f"{round(int(video_stream.get('bit_rate', 0)) / 1000, 1)} kbps" if (video_stream and video_stream.get("bit_rate")) else "Mengikuti Total Bitrate"
        },
        "audio": {
            "Codec": f"{audio_stream.get('codec_long_name', 'N/A')} ({audio_stream.get('codec_name', '')})" if audio_stream else "Tidak ada audio",
            "Sample Rate": f"{audio_stream.get('sample_rate')} Hz" if audio_stream else "N/A",
            "Channel": f"{audio_stream.get('channels')} ch ({audio_stream.get('channel_layout', '')})" if audio_stream else "N/A",
            "Audio Bitrate": f"{round(int(audio_stream.get('bit_rate', 0)) / 1000, 1)} kbps" if (audio_stream and audio_stream.get("bit_rate")) else "N/A"
        }
    }


def _format_srt_time(seconds: float) -> str:
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def _format_short_time(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = seconds % 60
    return f"{mins:02d}:{secs:05.2f}"


def transcribe_media(
    file_path: str,
    model_size: str = "base",
    language: str = "auto",
    out_dir: str = "result",
    orig_stem: str = "transcript"
) -> dict:
    """Mentranskrip video/audio multi-bahasa dengan word-level timestamps."""
    if not HAS_WHISPER:
        raise RuntimeError("Library 'faster-whisper' belum terpasang. Jalankan: pip install faster-whisper")

    if model_size not in _whisper_cache:
        _whisper_cache[model_size] = WhisperModel(model_size, device="cpu", compute_type="int8")

    model = _whisper_cache[model_size]
    lang_arg = None if language == "auto" else language

    # word_timestamps=True melacak detik munculnya setiap kata secara spesifik
    segments, info = model.transcribe(
        file_path,
        language=lang_arg,
        beam_size=5,
        word_timestamps=True
    )

    lines_txt = []
    lines_srt = []
    segment_list = []

    for idx, seg in enumerate(segments, start=1):
        start_srt = _format_srt_time(seg.start)
        end_srt = _format_srt_time(seg.end)
        text_clean = seg.text.strip()

        lines_txt.append(f"[{_format_short_time(seg.start)} -> {_format_short_time(seg.end)}] {text_clean}")
        lines_srt.append(f"{idx}\n{start_srt} --> {end_srt}\n{text_clean}\n")

        words_data = []
        if seg.words:
            for w in seg.words:
                words_data.append({
                    "word": w.word.strip(),
                    "start": round(w.start, 2),
                    "end": round(w.end, 2),
                    "time_label": _format_short_time(w.start)
                })

        segment_list.append({
            "id": idx,
            "start": round(seg.start, 2),
            "end": round(seg.end, 2),
            "time_range": f"{_format_short_time(seg.start)} - {_format_short_time(seg.end)}",
            "text": text_clean,
            "words": words_data
        })

    full_text = "\n".join(lines_txt)
    srt_content = "\n".join(lines_srt)

    target_dir = Path(out_dir.strip() or "result")
    target_dir.mkdir(parents=True, exist_ok=True)

    txt_path = target_dir / f"{orig_stem}_transcript.txt"
    srt_path = target_dir / f"{orig_stem}_subtitle.srt"

    txt_path.write_text(full_text, encoding="utf-8")
    srt_path.write_text(srt_content, encoding="utf-8")

    return {
        "detected_language": f"{info.language.upper()} ({round(info.language_probability * 100, 1)}%)",
        "full_text": full_text,
        "segments": segment_list,
        "txt_path": str(txt_path.resolve()),
        "srt_path": str(srt_path.resolve())
    }