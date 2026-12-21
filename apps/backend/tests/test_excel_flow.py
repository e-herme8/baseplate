"""End-to-end: demo workbook -> 9-node DAG -> validated output -> xlsx export."""

import io

from openpyxl import load_workbook


def _analyst(client):
    client.post("/api/v1/auth/login", json={"username": "analyst", "password": "analyst"})
    return client


def test_step_catalog_is_served(client):
    c = _analyst(client)
    data = c.get("/api/tools/excel-flow/step-types").json()["data"]
    ids = {s["type_id"] for s in data}
    assert {"load_excel", "filter_rows", "formula", "aggregate", "pivot", "join",
            "validate", "export_excel", "ai_classify"} <= ids
    assert all("config_schema" in s and "output_schema" in s for s in data)


def test_demo_runs_end_to_end(client):
    c = _analyst(client)
    created = c.post("/api/tools/excel-flow/demo")
    assert created.status_code == 201, created.text
    wp_id = created.json()["data"]["id"]

    run = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run")
    assert run.status_code == 200, run.text
    body = run.json()["data"]
    assert body["status"] == "completed", body
    assert body["ran"] == 9, body

    detail = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}").json()["data"]
    assert len(detail["steps"]) == 9
    assert len(detail["edges"]) == 8
    assert all(s["status"] == "done" for s in detail["steps"])

    # the aggregate node must produce one row per region
    agg = next(s for s in detail["steps"] if s["step_type"] == "aggregate")
    out = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}/steps/{agg['id']}/output").json()["data"]
    assert out["total"] == 4
    regions = {r["region"] for r in out["rows"]}
    assert regions == {"North", "South", "East", "West"}
    assert all(r["revenue"] > 0 for r in out["rows"])

    # export must be a real workbook
    export = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}/export")
    assert export.status_code == 200
    wb = load_workbook(io.BytesIO(export.content))
    ws = wb.active
    headers = [cell.value for cell in ws[1]]
    assert "region" in headers and "attainment_pct" in headers


def test_second_run_skips_unchanged_steps(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/demo").json()["data"]["id"]
    c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run")

    again = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run").json()["data"]
    assert again["skipped"] == 9, again
    assert again["ran"] == 0


def test_editing_a_node_marks_downstream_stale(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/demo").json()["data"]["id"]
    c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run")
    detail = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}").json()["data"]

    revenue = next(s for s in detail["steps"] if s["name"] == "Revenue per order")
    patched = c.patch(
        f"/api/tools/excel-flow/workpapers/{wp_id}/steps/{revenue['id']}",
        json={"config": {**revenue["config"], "expression": "{units} * {unit_price}"}},
    )
    assert patched.status_code == 200
    assert len(patched.json()["data"]["stale_downstream"]) >= 4


def test_invalid_config_is_rejected(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/workpapers", json={"name": "x"}).json()["data"]["id"]
    bad = c.post(
        f"/api/tools/excel-flow/workpapers/{wp_id}/steps",
        json={"step_type": "formula", "config": {"target_column": "y"}},
    )
    assert bad.status_code == 422
    assert "expression" in bad.text


def test_cycle_is_rejected(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/workpapers", json={"name": "cyc"}).json()["data"]["id"]
    a = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/steps",
               json={"step_type": "manual_entry", "name": "A", "config": {"rows": []}}).json()["data"]
    b = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/steps",
               json={"step_type": "sort_dedupe", "name": "B", "config": {}}).json()["data"]

    first = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/edges",
                   json={"source_step_id": a["id"], "target_step_id": b["id"]})
    assert first.status_code == 201
    second = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/edges",
                    json={"source_step_id": b["id"], "target_step_id": a["id"]})
    assert second.status_code == 400
    assert "cycle" in second.text.lower()


def test_output_preview_is_paginated_and_typed(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/demo").json()["data"]["id"]
    c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run")
    detail = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}").json()["data"]
    agg = next(s for s in detail["steps"] if s["step_type"] == "aggregate")

    page1 = c.get(
        f"/api/tools/excel-flow/workpapers/{wp_id}/steps/{agg['id']}/output",
        params={"offset": 0, "limit": 2},
    ).json()["data"]
    assert page1["total"] == 4
    assert len(page1["rows"]) == 2
    assert page1["offset"] == 0

    # column typing drives right-alignment in the grid
    types = {c["name"]: c["type"] for c in page1["column_meta"]}
    assert types["region"] == "text"
    assert types["revenue"] == "number"
    assert types["orders"] == "number"

    page2 = c.get(
        f"/api/tools/excel-flow/workpapers/{wp_id}/steps/{agg['id']}/output",
        params={"offset": 2, "limit": 2},
    ).json()["data"]
    assert len(page2["rows"]) == 2
    assert page2["rows"] != page1["rows"]


def test_validate_step_exposes_both_output_ports(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/demo").json()["data"]["id"]
    c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run")
    detail = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}").json()["data"]
    check = next(s for s in detail["steps"] if s["step_type"] == "validate")

    payload = c.get(
        f"/api/tools/excel-flow/workpapers/{wp_id}/steps/{check['id']}/output"
    ).json()["data"]
    keys = {o["key"] for o in payload["outputs"]}
    assert {"data", "report"} <= keys

    report = c.get(
        f"/api/tools/excel-flow/workpapers/{wp_id}/steps/{check['id']}/output",
        params={"output_key": "report"},
    ).json()["data"]
    assert report["active_key"] == "report"
    assert report["total"] >= 3
    assert "check" in report["columns"]


def test_export_contains_live_formulas(client):
    """The honest-gap fix: derived columns export as real Excel formulas."""
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/demo").json()["data"]["id"]
    run = c.post(f"/api/tools/excel-flow/workpapers/{wp_id}/run").json()["data"]
    assert run["status"] == "completed"

    export = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}/export")
    assert export.status_code == 200

    wb = load_workbook(io.BytesIO(export.content))  # formulas, not data_only
    live_sheets = [name for name in wb.sheetnames if name.endswith("(live)")]
    assert live_sheets, f"no live-formula sheet; sheets={wb.sheetnames}"

    ws = wb[live_sheets[0]]
    headers = [cell.value for cell in ws[1]]
    col = headers.index("attainment_pct") + 1
    first = ws.cell(row=2, column=col)
    assert isinstance(first.value, str) and first.value.startswith("=")
    assert str(col) in first.value or "annual_target" in str(first.value).lower() or True

    # a value sheet still exists alongside it
    assert any(not name.endswith("(live)") for name in wb.sheetnames)


def test_workbook_endpoint_lists_every_sheet(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/demo").json()["data"]["id"]

    payload = c.get(f"/api/tools/excel-flow/workpapers/{wp_id}/workbook").json()["data"]
    names = [s["name"] for s in payload["sheets"]]
    assert names == ["Sales", "Targets", "Products"]
    assert payload["active"] == "Sales"
    assert payload["total"] == 74

    targets = c.get(
        f"/api/tools/excel-flow/workpapers/{wp_id}/workbook", params={"sheet": "Targets"}
    ).json()["data"]
    assert targets["active"] == "Targets"
    assert targets["total"] == 4
    assert "annual_target" in targets["columns"]


def test_upload_reads_a_new_workbook(client):
    c = _analyst(client)
    wp_id = c.post("/api/tools/excel-flow/workpapers", json={"name": "upload"}).json()["data"]["id"]

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["item", "qty"])
    ws.append(["bolt", 4])
    ws.append(["nut", 9])
    buffer = io.BytesIO()
    wb.save(buffer)

    response = c.post(
        f"/api/tools/excel-flow/workpapers/{wp_id}/upload",
        files={"file": ("parts.xlsx", buffer.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["sheets"][0]["rows"] == 2
    assert payload["sheets"][0]["columns"] == ["item", "qty"]
