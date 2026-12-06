
import asyncio
from decimal import Decimal

from app.core.database import AsyncSessionLocal
from app.modules.detection_models.models import DetectionModel
from app.modules.detection_models.repository import DetectionModelRepository

INITIAL_MODELS = [
    {
        "code": "zone_guard",
        "name": "Zona Pagar (Perimeter Guard)",
        "description": "Deteksi intrusi poligon berbasis titik kaki (bottom-center) dan jadwal aktif.",
        "requires_gpu": False,
        "vram_cost_mb": 0,
        "price_per_camera_monthly": Decimal("15000.00"),
        "default_config": {"dwell_seconds": 1.0, "grace_seconds": 1.0},
        "is_active": True,
    },
    {
        "code": "behavior_guard",
        "name": "Analitik Perilaku (Running, Loitering, Crowded)",
        "description": "Deteksi berlari cepat, berlama-lama (mondar-mandir), dan kerumunan scale-invariant.",
        "requires_gpu": False,
        "vram_cost_mb": 0,
        "price_per_camera_monthly": Decimal("20000.00"),
        "default_config": {
            "running_bh_per_sec": 1.8,
            "running_sustain_seconds": 0.5,
            "loitering_seconds": 12.0,
            "crowd_min_persons": 5,
            "crowd_dwell_seconds": 2.0,
        },
        "is_active": True,
    },
    {
        "code": "vadclip",
        "name": "Deteksi Kejahatan VadCLIP (4 Kategori)",
        "description": "Deteksi Perkelahian, Kecelakaan, Pembakaran, dan Pembobolan berbasis CLIP ViT-B/16.",
        "requires_gpu": True,
        "vram_cost_mb": 1200,
        "price_per_camera_monthly": Decimal("60000.00"),
        "default_config": {"anomaly_threshold": 0.55},
        "is_active": True,
    },
    {
        "code": "suspect_attribution",
        "name": "Tebak Pelaku (Re-ID + Role Cues)",
        "description": "Pelacakan identitas 10 menit (OSNet) dan atribusi peran penyerang vs korban.",
        "requires_gpu": True,
        "vram_cost_mb": 500,
        "price_per_camera_monthly": Decimal("30000.00"),
        "default_config": {"reid_sim_threshold": 0.60, "ir_margin_boost": 0.04},
        "requires_code": "vadclip",
        "is_active": True,
    },
    {
        "code": "fire",
        "name": "Deteksi Kebakaran & Asap",
        "description": "Model deteksi api dan asap (terdaftar di katalog, nonaktif sampai model siap).",
        "requires_gpu": True,
        "vram_cost_mb": 800,
        "price_per_camera_monthly": Decimal("25000.00"),
        "default_config": {"confidence_threshold": 0.50},
        "is_active": False,
    },
]


async def seed_models() -> None:
    async with AsyncSessionLocal() as session:
        repo = DetectionModelRepository(session)
        code_to_id: dict[str, object] = {}

        for item in INITIAL_MODELS:
            existing = await repo.get_by_code(item["code"])
            if existing is not None:
                code_to_id[existing.code] = existing.id
                print(f"[SKIP] Model '{existing.code}' sudah ada.")
                continue

            requires_model_id = None
            requires_code = item.get("requires_code")
            if requires_code:
                requires_model_id = code_to_id.get(requires_code)

            model = DetectionModel(
                code=item["code"],
                name=item["name"],
                description=item["description"],
                requires_gpu=item["requires_gpu"],
                vram_cost_mb=item["vram_cost_mb"],
                price_per_camera_monthly=item["price_per_camera_monthly"],
                default_config=item["default_config"],
                requires_model_id=requires_model_id,
                is_active=item["is_active"],
            )
            await repo.create(model)
            await session.commit()
            await session.refresh(model)
            code_to_id[model.code] = model.id
            print(f"[OK] Model '{model.code}' berhasil dibuat (active={model.is_active}).")


if __name__ == "__main__":
    asyncio.run(seed_models())
