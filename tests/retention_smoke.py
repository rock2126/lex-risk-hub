"""Exercise online alert retention against records of known receipt age in a disposable database."""

import re
import subprocess
import sys

from http_smoke import Browser, setting


def verify(base, project):
    if not re.fullmatch(r"lex-test-[0-9a-f]{12}", project):
        raise ValueError("Disposable test database required")
    api = Browser(base)
    api.login("admin", setting("ADMIN_PASSWORD"))
    db = project + "-db-1"

    def sql(statement):
        cmd = [
            "docker",
            "exec",
            "-i",
            db,
            "sh",
            "-c",
            'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql -N -B -u"$MYSQL_USER" "$MYSQL_DATABASE"',
        ]
        return subprocess.check_output(cmd, input=statement, text=True).strip()

    id = int(
        sql("""
        INSERT INTO risk_alert(source_id,status,priority,summary,occurred_at,detail,data_mode,received_at)
        VALUES(103,'pending','high','Retention boundary',UTC_TIMESTAMP(6),JSON_OBJECT(),'LIVE',UTC_TIMESTAMP(6)-INTERVAL 2 DAY);
        SELECT LAST_INSERT_ID();
    """)
    )
    url = f"/alerts/{id}?mode=live"
    assert api.request(url) == {}
    list_url = f"/alerts?mode=live&alertId={id}"
    assert api.request(list_url)["total"] == 1
    policy = api.request("/admin/policy?mode=live")
    api.request("/admin/policy?mode=live", "PUT", dict(policy, retentionDays=1))
    assert api.request(list_url)["total"] == 0
    assert (
        len(api.request("/alerts/csv?layout=console&mode=live&alertId=" + str(id))) == 1
    )
    api.request(url, expected=404)
    api.request(url, "PUT", dict(status="handled", revision=1), expected=409)
    assert (
        sql(f"SELECT COUNT(*) FROM risk_alert WHERE id={id} AND status='pending'")
        == "1"
    )
    latest = api.request("/admin/policy?mode=live")
    api.request(
        "/admin/policy?mode=live",
        "PUT",
        dict(latest, retentionDays=policy["retentionDays"]),
    )
    assert api.request(url) == {}
    sql(f"DELETE FROM risk_alert WHERE id={id}")
    print(
        "Passed: expired alerts leave Live lists, CSV, evidence and disposition; restoring the retention window recovers the original record"
    )


if __name__ == "__main__":
    verify(sys.argv[1], sys.argv[2])
