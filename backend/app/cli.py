"""账号管理命令行（工作台里还没有账号管理页）。

本机：      cd backend && .venv/bin/python -m app.cli create-user rita reviewer
Docker：    docker compose exec api python -m app.cli create-user rita reviewer
其他命令：  list-users / disable-user <名字> / enable-user <名字>

密码在终端里输入，不出现在命令行参数和 shell 历史里。连的是 DATABASE_URL（没设就是本机 SQLite）。
"""
from __future__ import annotations

import getpass
import sys

from . import auth


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "create-user" and len(args) == 2:
            name, role = args
            pw = getpass.getpass(f"{name} 的密码（至少 10 位）：")
            if pw != getpass.getpass("再输一次："):
                print("两次不一样", file=sys.stderr)
                return 1
            user = auth.create_user(name, pw, role)
            print(f"已建：{user['username']}（{user['role']}）")
        elif cmd == "list-users" and not args:
            for u in auth.list_users():
                print(f"{u['username']:<20} {u['role']:<9} {'停用' if u['disabled'] else '启用'}  {u['created_at']}")
        elif cmd in ("disable-user", "enable-user") and len(args) == 1:
            u = auth.set_disabled(args[0], cmd == "disable-user")
            print(f"{u['username']}：{'已停用' if u['disabled'] else '已启用'}")
        else:
            print(__doc__)
            return 2
    except (ValueError, KeyError) as e:
        print(f"没做成：{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
