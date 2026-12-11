"""Chạy máy chủ: python run.py"""
import logging
import sys

import uvicorn

from server.config import ROOT, Config, ConfigError, load_env_file


def main() -> None:
    load_env_file(ROOT / ".env")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        cfg = Config()
    except ConfigError as err:
        sys.exit(f"Lỗi cấu hình: {err}")
    from server.app import create_app

    # Không ghi access log của uvicorn: URL IPN/Return chứa dữ liệu thanh toán; Nginx đã ghi nhật ký.
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port, proxy_headers=True,
                forwarded_allow_ips=cfg.forwarded_allow_ips, access_log=not cfg.production, server_header=False)


if __name__ == "__main__":
    main()
