
import argparse
import asyncio
from getpass import getpass

from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.modules.users.models import UserRole
from app.modules.users.repository import UserRepository


async def seed_super_admin(email: str, full_name: str, password: str) -> None:
    async with AsyncSessionLocal() as session:
        repo = UserRepository(session)
        existing = await repo.get_by_email(email)
        if existing is not None:
            print(f"[SKIP] Akun '{existing.email}' sudah ada dengan role '{existing.role.value}'.")
            return

        user = await repo.create(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name,
            role=UserRole.SUPER_ADMIN,
        )
        print(f"[OK] Super Admin '{user.email}' (id={user.id}) berhasil dibuat.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Super Admin pertama Satpamku.")
    parser.add_argument("--email", required=True, help="Email super_admin")
    parser.add_argument("--name", default="Super Admin", help="Nama lengkap")
    parser.add_argument("--password", default=None, help="Password (opsional, akan diminta via prompt jika kosong)")
    args = parser.parse_args()

    password = args.password or getpass("Masukkan password Super Admin (min 8 karakter): ")
    if len(password) < 8:
        raise SystemExit("Error: password minimal 8 karakter.")

    asyncio.run(seed_super_admin(args.email, args.name, password))


if __name__ == "__main__":
    main()
