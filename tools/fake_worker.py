import argparse
import asyncio
import json
import uuid
from datetime import UTC, datetime

from app.infra.minio_client import MinioStorageClient
from app.infra.redis_client import close_redis, ensure_consumer_group, get_redis
from app.modules.events.consumer import ALARM_STREAM
from app.modules.scheduler.service import ACK_STREAM


async def send_fake_alarm(camera_id: str, predicted_class: str, score: float) -> None:
    event_uid = uuid.uuid4().hex[:8]
    snap_key = f"events/{camera_id}/{event_uid}/snapshot.jpg"
    clip_key = f"events/{camera_id}/{event_uid}/clip.mp4"

    try:
        storage = MinioStorageClient()
        storage.put_bytes(snap_key, b"FAKE_JPEG_DATA", "image/jpeg")
        storage.put_bytes(clip_key, b"FAKE_MP4_DATA", "video/mp4")
        print(f"[MinIO] Bukti dummy diunggah: {snap_key}, {clip_key}")
    except Exception as exc:
        print(f"[MinIO] Dilewati (tidak terhubung): {exc}")
        snap_key = ""
        clip_key = ""

    redis = get_redis()
    payload = {
        "camera_id": camera_id,
        "trigger_source": "zone_guard",
        "predicted_class": predicted_class,
        "peak_score": str(score),
        "suspect_track_id": "3",
        "meta": json.dumps({"triggers": ["zone_guard"], "simulated": True}),
        "clip_key": clip_key,
        "snapshot_key": snap_key,
        "occurred_at": datetime.now(UTC).isoformat(),
    }
    msg_id = await redis.xadd(ALARM_STREAM, payload)
    print(f"[Redis] Alarm simulasi dikirim ke '{ALARM_STREAM}' (id={msg_id}).")
    await close_redis()


async def run_fake_worker(
    worker_id: str,
    vram_total_mb: int,
    base_vram_mb: int,
) -> None:
    redis = get_redis()
    hb_key = f"worker:{worker_id}:hb"
    cmd_stream = f"worker:{worker_id}:cmd"
    cmd_group = f"worker-{worker_id}"
    await ensure_consumer_group(redis, cmd_stream, cmd_group)

    active_cameras: set[str] = set()
    print(
        f"[Worker Simulator] Aktif untuk worker_id={worker_id} | "
        f"listen='{cmd_stream}' | heartbeat='{hb_key}'. Tekan Ctrl+C untuk mematikan."
    )

    last_hb = 0.0
    try:
        while True:
            entries = await redis.xreadgroup(
                groupname=cmd_group,
                consumername="sim-1",
                streams={cmd_stream: ">"},
                count=10,
                block=1000,
            )
            if entries:
                for _, messages in entries:
                    for msg_id, fields in messages:
                        action = fields.get("action")
                        payload = json.loads(fields.get("payload", "{}"))
                        cam_id = str(payload.get("camera_id", ""))
                        cmd_id = fields.get("command_id", "")

                        if action == "START_CAMERA" and cam_id:
                            if cam_id not in active_cameras:
                                active_cameras.add(cam_id)
                                print(f"[CMD] START_CAMERA {cam_id} -> running={len(active_cameras)}")
                        elif action == "STOP_CAMERA" and cam_id:
                            if cam_id in active_cameras:
                                active_cameras.remove(cam_id)
                                print(f"[CMD] STOP_CAMERA {cam_id} -> running={len(active_cameras)}")

                        await redis.xadd(
                            ACK_STREAM,
                            {"command_id": cmd_id, "camera_id": cam_id, "ok": "true"},
                        )
                        await redis.xack(cmd_stream, cmd_group, msg_id)

            now_loop = asyncio.get_running_loop().time()
            if now_loop - last_hb >= 5.0:
                running = len(active_cameras)
                vram_used = (base_vram_mb + running * 600) if running > 0 else 0
                status_str = "online" if running > 0 else "idle"
                await redis.hset(
                    hb_key,
                    mapping={
                        "running_cameras": str(running),
                        "vram_used_mb": str(vram_used),
                        "vram_total_mb": str(vram_total_mb),
                        "cpu_pct": str(15.0 + running * 10.0),
                        "status": status_str,
                    },
                )
                await redis.expire(hb_key, 15)
                print(
                    f"[Heartbeat] status={status_str}, running={running}, "
                    f"vram={vram_used}/{vram_total_mb}MB"
                )
                last_hb = now_loop
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\n[Worker Simulator] Dimatikan. Status di BE akan menjadi offline setelah 15 detik.")
    finally:
        await close_redis()


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulator alarm & worker Satpamku tanpa GPU.")
    parser.add_argument("--mode", choices=["alarm", "worker"], default="alarm")
    parser.add_argument("--camera-id", help="UUID kamera target (untuk mode alarm)")
    parser.add_argument("--cls", default="Burglary", help="Nama kelas kejadian")
    parser.add_argument("--score", type=float, default=0.88, help="Peak score anomali")
    parser.add_argument("--worker-id", help="UUID worker terdaftar (untuk mode worker)")
    parser.add_argument("--vram-total", type=int, default=4096)
    parser.add_argument("--base-vram", type=int, default=600)
    args = parser.parse_args()

    if args.mode == "alarm":
        if not args.camera_id:
            raise SystemExit("Error: --camera-id wajib diisi pada mode alarm.")
        asyncio.run(send_fake_alarm(args.camera_id, args.cls, args.score))
    else:
        if not args.worker_id:
            raise SystemExit("Error: --worker-id wajib diisi pada mode worker.")
        asyncio.run(run_fake_worker(args.worker_id, args.vram_total, args.base_vram))


if __name__ == "__main__":
    main()
