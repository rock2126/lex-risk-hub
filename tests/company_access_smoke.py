"""Company-source ownership and record visibility on an isolated console."""

import secrets
import sys
from http_smoke import Browser, setting


def run(base):
    admin = Browser(base)
    admin.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))

    def reader(source):
        slug = secrets.token_hex(4)
        name = "scope-" + slug
        password = secrets.token_urlsafe(24)
        admin.request(
            "/admin/companies",
            "POST",
            dict(
                code=slug,
                name=name,
                active=True,
                products=["RG"],
                platforms=["MT5"],
                maxMt5Sources=1,
            ),
        )
        company = next(
            c["id"] for c in admin.request("/admin/companies") if c["code"] == slug
        )
        admin.request(
            "/users",
            "POST",
            dict(username=name, password=password, role="COMPANY_READER"),
        )
        user = next(u for u in admin.request("/users") if u["username"] == name)
        assert set(user["grants"]) == {"RULE_READ", "ALERT_READ"}
        admin.request(f"/users/{user['id']}/access", "PUT",
                      dict(role=user["role"], enabled=True, customAccess=True,
                           menus=["hub-risk"], revision=user["revision"]), expected=400)
        endpoint = f"/users/{user['id']}/company-access"
        client = Browser(base)
        client.login(name, password)
        assert client.request("/alerts")["total"] == 0
        scope = dict(
            companyId=company,
            sourceIds=[source],
            ruleTypes=[1],
            revision=user["revision"],
        )
        admin.request(endpoint, "PUT", scope)
        client.request("/session", expected=401)
        client.login(name, password)
        assert {s["id"] for s in client.request("/sources/options")} == {source}
        assert {(r["dataSourceId"], r["type"]) for r in client.request("/rules")} == {
            (source, 1)
        }
        assert client.request("/rules?mode=live") == []
        client.request("/dashboard", expected=403)
        client.request("/mt5/accounts?mode=live", expected=403)
        client.request("/sources", expected=403)
        return client, endpoint, scope

    second = admin.request("/admin/sources", "POST", dict(name="Company access test", platform="MT5"))["id"]
    template = next(r for r in admin.request("/rules") if r["type"] == 1 and r["dataSourceId"] == 2)
    admin.request("/rules", "POST", dict(template, dataSourceId=second, name="Company access test"))
    one, _, _ = reader(2)
    two, url, scope = reader(second)
    actual = one.request("/alerts")
    assert actual["total"] > 0 and all(
        r["sourceId"] == 2 and r["ruleType"] == 1 for r in actual["rows"]
    )
    row = next(r for r in actual["rows"] if r["login"] and str(r["login"]).isdigit())
    scoped_history = f"/alerts/accounts/2/{row['login']}"
    history = one.request(scoped_history)
    assert not history.get("snapshot") and all(r["ruleType"] == 1 for r in history["rows"])
    two.request(scoped_history, expected=404)
    one.request(scoped_history + "?mode=live", expected=404)
    alert = actual["rows"][0]["id"]
    assert one.request(f"/alerts/{alert}")
    two.request(f"/alerts/{alert}", expected=404)
    assert len(two.request("/alerts/csv?source=2")) == 1
    assert two.request("/alerts?source=2")["total"] == 0
    fresh = admin.request(url)
    admin.request(url, "PUT", dict(fresh, sourceIds=[2]), expected=409)
    third = admin.request("/admin/sources", "POST", dict(name="Over quota", platform="MT5"))["id"]
    other = admin.request("/admin/sources", "POST", dict(name="Wrong platform", platform="FIX"))["id"]
    admin.request(url, "PUT", dict(fresh, sourceIds=[third]), expected=409)
    admin.request(url, "PUT", dict(fresh, sourceIds=[other]), expected=400)
    assert admin.request(url) == fresh
    company = next(c for c in admin.request("/admin/companies") if c["id"] == fresh["companyId"])
    company_path = f"/admin/companies/{company['id']}"
    admin.request(company_path, "PUT", dict(company, products=["HUB"]))
    assert two.request("/rules") == []
    admin.request(url, "PUT", fresh, expected=400)
    admin.request(company_path, "PUT", dict(company, revision=company["revision"] + 1))
    assert {r["dataSourceId"] for r in two.request("/rules")} == {second}
    admin.request(url, "PUT", fresh)  # Reusing an owned source must not consume another slot.
    fresh = admin.request(url)
    admin.request(url, "PUT", dict(fresh, sourceIds=[]))
    two.request("/session", expected=401)
    print(
        "Passed: company ownership, source/type visibility, detail, CSV, mode, session revocation and atomic conflict rollback"
    )


if __name__ == "__main__":
    run(sys.argv[1])
