"""管理用コマンド。

  python -m app.manage add-admin <ユーザ名>        パスワードを対話で入力して管理者を追加・更新
  python -m app.manage backup [出力先.db]          稼働中でもDBを安全にコピー（既定 data/backup/app-日時.db）
  python -m app.manage list-expired                保存期限を過ぎた開催回を表示
  python -m app.manage purge-expired [--yes]       保存期限を過ぎた開催回を削除（--yes がなければ表示のみ）
  python -m app.manage validate                    設問データ（content/*.yaml）を検証
"""
from __future__ import annotations

import getpass
import os
import sys
from datetime import date, datetime
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[1]
    if cmd == "validate":
        from .content import main as validate
        return validate([argv[0]] + argv[2:])
    from .main import DATA_DIR, db, hash_password  # DB を開く
    from .db import JST, now
    if cmd == "add-admin":
        user = argv[2] if len(argv) > 2 else input("ユーザ名: ").strip()
        pw = os.environ.get("NEW_ADMIN_PASSWORD") or getpass.getpass("パスワード（10文字以上）: ")
        if len(pw) < 10:
            print("パスワードは10文字以上にしてください")
            return 1
        db.x("INSERT INTO admins(username, password_hash, created_at) VALUES (?,?,?) ON CONFLICT(username)"
             " DO UPDATE SET password_hash=excluded.password_hash", (user, hash_password(pw), now()))
        db.audit("cli", "admin.add", user)
        print(f"管理者 {user} を登録しました")
        return 0
    if cmd == "backup":
        dest = Path(argv[2]) if len(argv) > 2 else DATA_DIR / "backup" / f"app-{datetime.now(JST):%Y%m%d-%H%M%S}.db"
        dest.parent.mkdir(parents=True, exist_ok=True)
        db.backup(dest)
        print(dest)
        return 0
    if cmd in ("list-expired", "purge-expired"):
        today = date.today().isoformat()
        rows = db.q("SELECT id, name, retention_until FROM events WHERE retention_until IS NOT NULL"
                    " AND retention_until < ?", (today,))
        for r in rows:
            print(f"{r['id']}\t{r['retention_until']}\t{r['name']}")
        if cmd == "purge-expired" and "--yes" in argv:
            for r in rows:
                db.x("DELETE FROM events WHERE id=?", (r["id"],))
                db.audit("cli", "event.purge_expired", r["name"])
            print(f"{len(rows)} 件を削除しました")
        elif cmd == "purge-expired":
            print(f"{len(rows)} 件が対象です。削除するには --yes を付けてください")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
