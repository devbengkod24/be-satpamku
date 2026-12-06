import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class MediaMTXClient:
    def __init__(self) -> None:
        settings = get_settings()
        self.api_url = settings.MEDIAMTX_API_URL.rstrip("/")
        self.webrtc_url = settings.MEDIAMTX_WEBRTC_URL.rstrip("/")
        self.rtsp_url = settings.MEDIAMTX_RTSP_URL.rstrip("/")

    async def add_path(self, path_name: str, source_rtsp: str) -> bool:
        url = f"{self.api_url}/v3/config/paths/add/{path_name}"
        payload = {"source": source_rtsp, "sourceOnDemand": False}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code in (200, 201):
                    return True
                logger.warning("MediaMTX add_path %s -> %s", path_name, resp.status_code)
                return False
        except Exception as exc:
            logger.warning("MediaMTX add_path skipped (%s): %s", path_name, exc)
            return False

    async def remove_path(self, path_name: str) -> bool:
        url = f"{self.api_url}/v3/config/paths/delete/{path_name}"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.delete(url)
                return resp.status_code in (200, 204, 404)
        except Exception as exc:
            logger.warning("MediaMTX remove_path skipped (%s): %s", path_name, exc)
            return False

    def build_webrtc_url(self, path_name: str) -> str:
        return f"{self.webrtc_url}/{path_name}/whep"

    def build_rtsp_url(self, path_name: str) -> str:
        return f"{self.rtsp_url}/{path_name}"
