import asyncio
import base64
import ipaddress
import json
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import HTTPException, status


@dataclass
class RtspProbeResult:
    reachable: bool
    codec: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    snapshot_base64: str | None = None
    error: str | None = None


def mask_rtsp_url(rtsp_url: str) -> str:
    parsed = urlparse(rtsp_url)
    host = parsed.hostname or "unknown"
    port = f":{parsed.port}" if parsed.port else ""
    scheme = parsed.scheme or "rtsp"
    if parsed.username or parsed.password:
        return f"{scheme}://***:***@{host}{port}/***"
    return f"{scheme}://{host}{port}/***"


def validate_rtsp_url(rtsp_url: str, *, allow_private: bool) -> None:
    parsed = urlparse(rtsp_url.strip())
    if parsed.scheme not in ("rtsp", "rtsps") or not parsed.hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL harus menggunakan protokol rtsp:// atau rtsps:// dengan hostname valid.",
        )

    if allow_private:
        return

    hostname = parsed.hostname.lower()
    if hostname in ("localhost", "127.0.0.1", "::1"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Host lokal/private diblokir oleh proteksi SSRF.",
        )

    try:
        ip_str = socket.gethostbyname(hostname)
        ip_obj = ipaddress.ip_address(ip_str)
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hostname RTSP tidak dapat di-resolve.",
        )

    if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alamat IP private/lokal diblokir oleh proteksi SSRF.",
        )


def _parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or "/" not in rate_str:
        return None
    num_s, den_s = rate_str.split("/", 1)
    try:
        num = float(num_s)
        den = float(den_s)
        return round(num / den, 2) if den > 0 else None
    except ValueError:
        return None


async def probe_rtsp_stream(rtsp_url: str, *, timeout_sec: int = 8) -> RtspProbeResult:
    ffprobe_cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_streams",
        "-rtsp_transport",
        "tcp",
        rtsp_url,
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *ffprobe_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except FileNotFoundError:
        return RtspProbeResult(reachable=False, error="ffprobe tidak terpasang di server.")
    except TimeoutError:
        return RtspProbeResult(reachable=False, error="Timeout saat menghubungi stream RTSP.")

    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="ignore").strip() or "Gagal membaca stream RTSP."
        return RtspProbeResult(reachable=False, error=err_msg)

    data = json.loads(stdout.decode("utf-8", errors="ignore") or "{}")
    video_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
        None,
    )
    if video_stream is None:
        return RtspProbeResult(reachable=False, error="Stream video tidak ditemukan di RTSP.")

    fps = _parse_fps(video_stream.get("r_frame_rate")) or _parse_fps(
        video_stream.get("avg_frame_rate")
    )
    snapshot_b64 = await _capture_snapshot_base64(rtsp_url, timeout_sec=timeout_sec)

    return RtspProbeResult(
        reachable=True,
        codec=video_stream.get("codec_name"),
        width=video_stream.get("width"),
        height=video_stream.get("height"),
        fps=fps,
        snapshot_base64=snapshot_b64,
    )


async def _capture_snapshot_base64(rtsp_url: str, *, timeout_sec: int) -> str | None:
    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-rtsp_transport",
        "tcp",
        "-i",
        rtsp_url,
        "-frames:v",
        "1",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "pipe:1",
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *ffmpeg_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except (FileNotFoundError, TimeoutError):
        return None

    if proc.returncode != 0 or not stdout:
        return None
    return base64.b64encode(stdout).decode("ascii")
