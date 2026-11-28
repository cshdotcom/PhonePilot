"""PhonePilot CLI：standalone / api / worker / scheduler / init-db / createsuperuser。"""

from __future__ import annotations

import argparse
import sys

import uvicorn

from phonepilot import __version__
from phonepilot.config import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phonepilot", description="PhonePilot - 自部署 Android 自动化平台")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("standalone", help="单进程运行 API + Worker + 调度器（默认推荐）")
    sub.add_parser("api", help="仅运行 API 服务")
    sub.add_parser("worker", help="仅运行 Worker")
    sub.add_parser("scheduler", help="仅运行调度器")
    sub.add_parser("init-db", help="初始化数据库（建表 + 种子数据）")
    sp = sub.add_parser("createsuperuser", help="创建管理员（交互式）")
    sp.add_argument("--username", default="")
    sp.add_argument("--password", default="")

    args = parser.parse_args(argv)
    if not args.command:
        args.command = "standalone"

    settings = Settings()

    if args.command in ("standalone", "api", "worker", "scheduler"):
        # 进程角色覆盖
        overrides = {
            "standalone": (True, True),
            "api": (False, False),
            "worker": (True, False),
            "scheduler": (False, True),
        }[args.command]
        object.__setattr__(settings, "start_worker", overrides[0])
        object.__setattr__(settings, "start_scheduler", overrides[1])

        from phonepilot.main import create_app

        app = create_app(settings)
        uvicorn.run(
            app,
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
        )
        return 0

    if args.command == "init-db":
        from phonepilot.db import build_engine, init_db, seed_defaults

        engine = build_engine(settings.database_url)
        init_db(engine)
        seed_defaults(engine)
        print(f"数据库初始化完成: {settings.database_url}")
        return 0

    if args.command == "createsuperuser":
        username = args.username or input("管理员用户名: ").strip()
        password = args.password or input("管理员密码（至少8位）: ").strip()
        if len(password) < 8:
            print("密码至少 8 位")
            return 1
        from phonepilot.db import build_engine, init_db, make_sessionmaker
        from phonepilot.models import User
        from phonepilot.security import hash_password

        engine = build_engine(settings.database_url)
        init_db(engine)
        sm = make_sessionmaker(engine)
        with sm() as db:
            if db.query(User).filter(User.username == username).count():
                print("用户已存在")
                return 1
            db.add(User(username=username, password_hash=hash_password(password), role="admin"))
            db.commit()
        print(f"管理员 {username} 创建成功")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
