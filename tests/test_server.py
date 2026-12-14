"""REST API サーバー（``server``）のテスト。

CLI のテスト（``test_end_to_end.TestCLI``）と同じ内容を確かめる。
"""

import json

import pytest
from fastapi.testclient import TestClient

from alpha_signal_evaluation.server import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_validate(client, dataset):
    res = client.post("/validate", json={"config": str(dataset.write_config())})
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True
    assert res.json()["errors"] == []


def test_validate_skip_files(client, dataset):
    config = dataset.write_config()
    (dataset.root / "signals").rename(dataset.root / "moved")
    res = client.post("/validate", json={"config": str(config)})
    assert res.json()["ok"] is False
    res = client.post("/validate", json={"config": str(config), "skip_files": True})
    assert res.json()["ok"] is True, res.json()


def test_validate_fails(client, dataset):
    res = client.post(
        "/validate", json={"config": str(dataset.write_config(metrics=[{"name": "nope"}]))}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert any("nope" in e for e in body["errors"])


@pytest.mark.parametrize("path", ["/validate", "/run"])
def test_invalid_structure(client, dataset, path):
    res = client.post(path, json={"config": str(dataset.write_config(horizon=[1]))})
    assert res.status_code == 422
    assert all(isinstance(m, str) for m in res.json()["detail"])


@pytest.mark.parametrize("path", ["/validate", "/run"])
def test_missing_config(client, tmp_path, path):
    res = client.post(path, json={"config": str(tmp_path / "missing.yaml")})
    assert res.status_code == 404


def test_unknown_field(client, dataset):
    res = client.post("/validate", json={"config": str(dataset.write_config()), "nope": 1})
    assert res.status_code == 422


def test_run(client, dataset, tmp_path):
    out = tmp_path / "server_out"
    res = client.post("/run", json={"config": str(dataset.write_config()), "output_dir": str(out)})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["errors"] == {}
    assert body["output_dir"] == str(out)
    assert [s["status"] for s in body["status"]] == ["ok"] * len(body["status"])
    assert set(body["status"][0]) == {"metric", "name", "status", "elapsed_sec"}
    assert (out / "report.xlsx").exists()
    assert json.loads((out / "run_info.json").read_text())["state"] == "finished"


def test_run_parallel(client, dataset, tmp_path):
    out = tmp_path / "server_parallel"
    res = client.post(
        "/run",
        json={"config": str(dataset.write_config()), "output_dir": str(out), "n_jobs": 2},
    )
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True


def test_run_semantic_error_writes_nothing(client, dataset, tmp_path):
    out = tmp_path / "server_bad"
    config = dataset.write_config(metrics=[{"name": "nope"}])
    res = client.post("/run", json={"config": str(config), "output_dir": str(out)})
    assert res.status_code == 422
    assert any("nope" in e for e in res.json()["detail"])
    assert not out.exists()


def test_run_failed_metric(client, dataset, tmp_path, monkeypatch):
    from alpha_signal_evaluation.metrics.ic import InformationCoefficient

    def boom(self, data):
        raise RuntimeError("boom")

    monkeypatch.setattr(InformationCoefficient, "compute", boom)
    out = tmp_path / "server_failed"
    res = client.post(
        "/run", json={"config": str(dataset.write_config()), "output_dir": str(out), "n_jobs": 1}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is False
    assert "boom" in body["errors"]["ic"]
    assert {s["metric"]: s["status"] for s in body["status"]}["ic"] == "failed"
    assert (out / "run_info.json").exists()


def test_metrics(client):
    res = client.get("/metrics")
    assert res.status_code == 200
    by_name = {m["name"]: m for m in res.json()}
    assert "ic" in by_name and "n_quantiles" in by_name["quantile"]["params"]
    ic = by_name["ic"]
    assert ic["params"]["method"] == "spearman"
    assert set(ic["params"]) == set(ic["params_schema"])
    assert ic["requires"] == sorted(ic["requires"])
