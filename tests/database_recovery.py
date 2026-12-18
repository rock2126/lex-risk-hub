"""Restore a consistent backup into an empty MySQL instance owned by the install test."""

import os
import secrets
import subprocess
import tempfile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mysql_backup import backup as write_backup
from time import monotonic, sleep


def verify_restore(source):
    name = "lex-restore-" + secrets.token_hex(6)
    env = dict(
        os.environ,
        MYSQL_ROOT_PASSWORD=secrets.token_urlsafe(32),
        MYSQL_PASSWORD=secrets.token_urlsafe(32),
    )
    database = subprocess.check_output(
        ["docker", "exec", source, "printenv", "MYSQL_DATABASE"], text=True
    ).strip()
    user = subprocess.check_output(
        ["docker", "exec", source, "printenv", "MYSQL_USER"], text=True
    ).strip()
    table_count = subprocess.check_output(
        [
            "docker", "exec", source, "sh", "-c",
            'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -BN "$MYSQL_DATABASE" '
            '-e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"',
        ],
        text=True,
    ).strip()
    env.update(MYSQL_DATABASE=database, MYSQL_USER=user)
    image = subprocess.check_output(
        ["docker", "inspect", "--format", "{{.Config.Image}}", source], text=True
    ).strip()
    root = 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot'
    flags = [
        item
        for key in (
            "MYSQL_ROOT_PASSWORD",
            "MYSQL_PASSWORD",
            "MYSQL_USER",
            "MYSQL_DATABASE",
        )
        for item in ("-e", key)
    ]
    with tempfile.TemporaryFile() as backup:
        write_backup(source, backup)
        backup.seek(0)
        try:
            subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "-d",
                    "--name",
                    name,
                    *flags,
                    image,
                ],
                check=True,
                env=env,
                stdout=subprocess.DEVNULL,
            )
            deadline = monotonic() + 360
            while True:
                # The temporary initialization server has no TCP listener.
                result = subprocess.run(
                    [
                        "docker",
                        "exec",
                        name,
                        "sh",
                        "-c",
                        root
                        + ' --protocol=TCP -h127.0.0.1 -e "SELECT 1" "$MYSQL_DATABASE"',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if not result.returncode:
                    break
                if monotonic() > deadline:
                    raise TimeoutError("Recovery database did not start")
                sleep(1)
            start = monotonic()
            subprocess.run(
                ["docker", "exec", "-i", name, "sh", "-c", root + ' "$MYSQL_DATABASE"'],
                stdin=backup,
                check=True,
            )
            result = subprocess.check_output(
                [
                    "docker",
                    "exec",
                    name,
                    "sh",
                    "-c",
                    root
                    + " -BN \"$MYSQL_DATABASE\" -e \"SELECT COUNT(*) FROM retained_risk_alert WHERE data_mode='DEMO';SELECT timezone FROM console_policy WHERE data_mode='DEMO';SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()\"",
                ],
                text=True,
            ).splitlines()
            assert result[:2] == ["1964", "Asia/Shanghai"] and result[2] == table_count
            return dict(
                restoreSeconds=round(monotonic() - start, 3),
                restoredDemoAlerts=1964,
                restoredTables=int(result[2]),
            )
        finally:
            subprocess.run(
                ["docker", "rm", "-fv", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
