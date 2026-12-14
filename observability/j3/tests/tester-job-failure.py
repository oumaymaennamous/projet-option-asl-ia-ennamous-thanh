
#!/usr/bin/env python3
"""Validation fonctionnelle de l'alerte MLOpsJobFailed."""

import json
import time
import urllib.request
import urllib.parse

PROM = "http://127.0.0.1:9090"
AM = "http://127.0.0.1:9093"

JOB = "observability-test-failure"
ALERT = "MLOpsJobFailed"
GROUP = "mlops.jobs.rules"

SELECTOR = (
    '{namespace="mlops",'
    f'job_name="{JOB}"'
    '}'
)

FAILED = (
    'kube_job_failed{namespace="mlops",'
    f'job_name="{JOB}",'
    'condition="true"}'
)


def api(base, path, params=None):

    url = base + path

    if params:
        url += "?" + urllib.parse.urlencode(params)

    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def query(expression):

    data = api(
        PROM,
        "/api/v1/query",
        {"query": expression}
    )

    if data.get("status") != "success":
        raise RuntimeError(data)

    values = [
        float(r["value"][1])
        for r in data["data"]["result"]
    ]

    return max(values) if values else None


def matching_alert(labels):

    return (
        labels.get("alertname") == ALERT
        and labels.get("namespace") == "mlops"
        and labels.get("job_name") == JOB
    )


def alert_state():

    data = api(PROM, "/api/v1/rules")

    if data.get("status") != "success":
        raise RuntimeError(data)

    for group in data["data"]["groups"]:

        if group["name"] != GROUP:
            continue

        for rule in group["rules"]:

            if rule["name"] != ALERT:
                continue

            if rule.get("health") != "ok":
                raise RuntimeError("Regle non saine")

            for alert in rule.get("alerts", []):

                if matching_alert(alert["labels"]):
                    return alert["state"]

            return "inactive"

    raise RuntimeError("Regle introuvable")


def alertmanager_count():

    alerts = api(AM, "/api/v2/alerts")

    return sum(
        matching_alert(a["labels"])
        for a in alerts
    )


seen_active = False
seen_failed = False
seen_pending = False
seen_firing = False
seen_received = False

deadline = time.monotonic() + 900

while time.monotonic() < deadline:

    print("\n" + "=" * 55)
    print(time.strftime(
        "%Y-%m-%d %H:%M:%S UTC",
        time.gmtime()
    ))

    try:

        ksm = query(
            'max(up{namespace="monitoring",'
            'service="monitoring-kube-state-metrics"})'
        )

        active = query(
            f"kube_job_status_active{SELECTOR}"
        )

        failed_pods = query(
            f"kube_job_status_failed{SELECTOR}"
        )

        failed = query(FAILED)

        state = alert_state()
        received = alertmanager_count()

        print("KSM up :", ksm)
        print("Pods actifs :", active)
        print("Pods echoues :", failed_pods)
        print("Job Failed :", failed)
        print("Etat alerte :", state)
        print("Alertmanager :", received)

        if active is not None and active > 0:
            seen_active = True

        if failed == 1 and ksm == 1:
            seen_failed = True

        if state == "pending":
            seen_pending = True

        if state == "firing":
            seen_firing = True

        if state == "firing" and received > 0:
            seen_received = True

        if all([
            seen_failed,
            seen_firing,
            seen_received
        ]):
            break

    except Exception as error:

        print("Erreur temporaire :", error)

    time.sleep(10)


print("\n=== BILAN FINAL ===")
print("Job actif observe :", seen_active)
print("Echec definitif valide :", seen_failed)
print("Pending observe :", seen_pending)
print("Firing observe :", seen_firing)
print("Reception Alertmanager :", seen_received)

if all([
    seen_active,
    seen_failed,
    seen_pending,
    seen_firing,
    seen_received
]):
    print("DECLENCHEMENT VALIDE")
else:
    print("VALIDATION INCOMPLETE - A ANALYSER")
    raise SystemExit(1)
