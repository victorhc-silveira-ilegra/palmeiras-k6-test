"""Exercita pontos de entrada operacionais com AWS, SSM e arquivos simulados."""

import datetime as dt
import json
import os
import runpy
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/operations"))

import diagnose_hml
import ec2_smoke
import hml_hosts
import hml_telemetry
import recon_hml
from hml_context import ROOT, Aws
from hml_logs import cloudwatch_logs

NOW = dt.datetime(2026, 12, 11, 12, tzinfo=dt.timezone.utc)
TOPOLOGY = {
    "account": "fixture",
    "region": "us-east-1",
    "mode": "current",
    "alb": {"LoadBalancerArn": "fixture-alb", "LoadBalancerName": "fixture"},
    "instances": [{"InstanceId": "i-fixture"}],
    "rds_cluster": "fixture-db",
}


def test_tunnel_start_failure_and_timeout(monkeypatch):
    connection = Mock(side_effect=OSError("porta ainda indisponível"))
    monkeypatch.setattr(ec2_smoke, "socket", Mock(create_connection=connection))
    with pytest.raises(RuntimeError, match="falhou ao iniciar"):
        ec2_smoke.wait_for_tunnel(8080, Mock(poll=lambda: 1))
    monkeypatch.setattr(ec2_smoke, "time", Mock(monotonic=Mock(side_effect=[0, 31])))
    with pytest.raises(RuntimeError, match="não abriu a porta"):
        ec2_smoke.wait_for_tunnel(8080, Mock())


def test_aws_paginates_until_next_token_is_repeated(monkeypatch):
    client = Aws()
    pages = Mock(side_effect=[{"Items": [{"id": 1}], "NextToken": "p2"}, {"Items": [{"id": 2}], "NextToken": "p2"}])
    monkeypatch.setattr(client, "call", pages)
    assert list(client.pages("fixture", "list", "Items")) == [{"id": 1}, {"id": 2}]
    assert pages.call_args.kwargs["next_token"] == "p2"


def test_cloudwatch_logs_keep_nginx_evidence_and_shared_rds_context():
    client = Mock()

    def pages(service, action, key, **params):
        if key == "logStreams":
            return iter([{"logStreamName": "fixture-i-fixture"}])
        return iter([{"timestamp": 1, "message": "evento de teste"}])

    client.pages.side_effect = pages
    result = cloudwatch_logs(client, TOPOLOGY, NOW, NOW)
    assert result["nginx_current_instances"]["data"][0]["timestamp"] == 1
    assert result["rds_slowquery"]["data"]["attributed_to_run"] is False


def test_host_failure_sanitizes_non_string_ssm_response():
    client = Mock()
    client.call.side_effect = [
        {"Command": {"CommandId": "command-id"}},
        {"Status": "Failed", "StandardErrorContent": None},
    ]
    result = hml_hosts.inspect_host(client, TOPOLOGY, "i-fixture", NOW, NOW)
    assert result == {"status": "error", "error": "None"}


def test_telemetry_metrics_only_stops_on_observed_504(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["telemetry", "--watch", "--stop-on-504", "--metrics-only", "--json"])
    monkeypatch.setattr(hml_telemetry, "discover", lambda *_: TOPOLOGY)
    monkeypatch.setattr(hml_telemetry, "load_window", lambda *_: (NOW, NOW, None))
    monkeypatch.setattr(
        hml_telemetry, "collect_metrics", lambda *_: {"alb_elb_504": {"status": "ok", "data": [{"Sum": 1}]}}
    )
    assert hml_telemetry.main() == 0
    report = json.loads((tmp_path / "reports/live_telemetry_stream.log").read_text())
    assert report["cw_metrics"]["alb_elb_504"]["data"] == [{"Sum": 1}]


def test_telemetry_associates_each_host_with_its_observation(monkeypatch):
    monkeypatch.setattr(hml_telemetry, "collect_metrics", lambda *_: {})
    monkeypatch.setattr(hml_telemetry, "cloudwatch_logs", lambda *_: {})
    monkeypatch.setattr(hml_telemetry, "inspect_host", lambda *args: {"id": args[2]})
    result = hml_telemetry.collect(Mock(), TOPOLOGY, NOW, NOW, include_access=False)
    assert result["ec2_ssm"] == {"i-fixture": {"id": "i-fixture"}}


def test_recon_reports_read_only_inventory(monkeypatch, capsys):
    client = Mock()
    client.call.side_effect = [
        {"Attributes": [{"Key": "access_logs.s3.enabled", "Value": "true"}]},
        {"Listeners": [{"Port": 443}]},
        {"DBClusters": [{"DBClusterIdentifier": "fixture-db", "Status": "available"}]},
    ]
    monkeypatch.setattr(recon_hml, "Aws", lambda: client)
    monkeypatch.setattr(recon_hml, "discover", lambda _: dict(TOPOLOGY))
    recon_hml.main()
    result = json.loads(capsys.readouterr().out)
    assert result["listeners"]["data"] == [{"Port": 443}]
    assert result["rds_shared_context"]["data"][0]["id"] == "fixture-db"


def test_diagnosis_requires_manifest(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["diagnose", "--run", "fixture"])
    monkeypatch.setattr(diagnose_hml, "load_window", lambda *_: (NOW, NOW, None))
    with pytest.raises(ValueError, match="manifesto"):
        diagnose_hml.main()


def test_diagnosis_includes_azion_and_failed_k6_threshold(monkeypatch, tmp_path):
    manifest = {
        "run_id": "r1",
        "account": "fixture",
        "region": "us-east-1",
        "topology_mode": "current",
        "alb_arn": "fixture-alb",
        "instance_ids": ["i-fixture"],
        "status": "failed",
        "exit_code": 1,
    }
    reports = tmp_path / "reports"
    reports.mkdir()
    summary = {"scenario": {"run_id": "r1"}, "metrics": {"http_req_duration": {"thresholds": {"p95": {"ok": False}}}}}
    (reports / "summary-r1.json").write_text(json.dumps(summary))
    monkeypatch.setattr(sys, "argv", ["diagnose", "--run", "fixture", "--azion-log", "fixture.csv"])
    monkeypatch.setattr(diagnose_hml, "ROOT", tmp_path)
    monkeypatch.setattr(diagnose_hml, "discover", lambda *_: TOPOLOGY)
    monkeypatch.setattr(diagnose_hml, "historical_topology", lambda *_: TOPOLOGY)
    monkeypatch.setattr(diagnose_hml, "load_window", lambda *_: (NOW, NOW, manifest))
    monkeypatch.setattr(
        diagnose_hml,
        "collect",
        lambda *args, **kwargs: {
            "alb_access_logs": {"status": "ok"},
            "traces": {"status": "unavailable"},
        },
    )
    monkeypatch.setattr(diagnose_hml, "azion_logs", lambda *_: {"records": 1})
    diagnose_hml.main()
    result = json.loads((reports / "runs/r1-diagnostico.json").read_text())
    assert result["azion"]["data"] == {"records": 1}
    assert "O perfil reprovou os limites de latência." in result["findings"]


def test_sentinel_executes_watcher_with_original_arguments(monkeypatch):
    execute = Mock()
    monkeypatch.setattr(os, "execv", execute)
    monkeypatch.setattr(sys, "argv", ["sentinel", "--metrics-only"])
    runpy.run_path(str(ROOT / "scripts/operations/sentinel_watch.py"), run_name="__main__")
    assert execute.call_args.args[1][-3:] == ["--watch", "--stop-on-504", "--metrics-only"]


def test_telemetry_cli_collects_logs_for_a_single_window(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["telemetry", "--json"])
    monkeypatch.setattr(hml_telemetry, "discover", lambda *_: TOPOLOGY)
    monkeypatch.setattr(hml_telemetry, "load_window", lambda *_: (NOW, NOW, None))
    collector = Mock(return_value={"cw_logs": {"status": "ok"}})
    monkeypatch.setattr(hml_telemetry, "collect", collector)

    assert hml_telemetry.main() == 0
    assert json.loads(capsys.readouterr().out)["cw_logs"]["status"] == "ok"
    assert collector.call_args.kwargs == {"include_hosts": True, "include_access": True}
