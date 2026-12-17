#!/usr/bin/env python3
"""Docker 启动入口：自动修正 /app/data 宿主机挂载目录归属为 PUID:PGID 并降权启动应用。"""

import os
import subprocess
import sys
from pathlib import Path


def main():
    puid = int(os.environ.get("PUID", "1000"))
    pgid = int(os.environ.get("PGID", "1000"))
    data_dir = Path("/app/data")
    data_dir.mkdir(parents=True, exist_ok=True)

    # 仅在当前以 root 启动且配置了非 0 UID 时自动修正 /app/data 权限并降权
    if hasattr(os, "geteuid") and os.geteuid() == 0 and puid > 0:
        try:
            subprocess.run(
                ["chown", "-R", f"{puid}:{pgid}", str(data_dir)],
                check=False,
            )
        except Exception:
            pass
        os.environ.setdefault("HOME", "/tmp")
        os.setgid(pgid)
        os.setuid(puid)

    cmd = sys.argv[1:] or ["python3", "app.py", "--host", "0.0.0.0", "--port", "5200", "--no-browser"]
    os.execvp(cmd[0], cmd)


if __name__ == "__main__":
    main()
