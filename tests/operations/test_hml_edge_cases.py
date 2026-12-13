"""Verifica cenários de falha e compatibilidade da operação com serviços simulados."""

import argparse
import datetime as dt
import json
import runpy
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/operations"))

import diagnose_hml
import ec2_smoke
import hml_context
import hml_hosts
import run_hml
from test_hml_alignment import FixtureAws

OPS = Path(hml_context.ROOT, "scripts/operations")
NOW = dt.datetime(2026, 12, 11, 12, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize(
    "resource, values, message",
    [
        (("elbv2", "describe-load-balancers"), {"LoadBalancers": [{"LoadBalancerArn": "outro"}]}, "ARN inesperado"),
        (("elbv2", "describe-target-groups"), {"TargetGroups": [{"TargetGroupArn": "outro"}]}, "ARN inesperado"),
        (("elbv2", "describe-target-groups"), {"TargetGroups": [{"LoadBalancerArns": []}]}, "não pertence ao ALB"),
        (
            ("autoscaling", "describe-auto-scaling-groups"),
            {"AutoScalingGroups": [{"Instances": []}]},
            "Nenhuma instância",
        ),
        (("ec2", "describe-instances"), {"Reservations": []}, "Inventário EC2 diverge"),
    ],
)
def test_topology_rejects_inconsistent_inventory(resource, values, message):
    client = FixtureAws()
    key = next(iter(values))
    if values[key]:
        client.responses[resource][key][0].update(values[key][0])
    else:
        client.responses[resource] = values
    with pytest.raises(RuntimeError, match=message):
        hml_context.discover(client, "current")


def test_legacy_topology_requires_configured_target_and_ssm(monkeypatch):
    client = FixtureAws()
    config = hml_context.CONFIG["legacy"]
    instance = config["instance"]
    lb_response = client.responses[("elbv2", "describe-load-balancers")]["LoadBalancers"][0]
    group = client.responses[("elbv2", "describe-target-groups")]["TargetGroups"][0]
    prefix = client.alb.split("loadbalancer")[0]
    lb_response["LoadBalancerArn"] = prefix + f"loadbalancer/app/{config['alb']}/fixture"
    group["TargetGroupArn"] = prefix + f"targetgroup/{config['target_group']}/fixture"
    group["LoadBalancerArns"] = [lb_response["LoadBalancerArn"]]
    with pytest.raises(RuntimeError, match="legada ausente"):
        hml_context.discover(client, "legacy")
    health = client.responses[("elbv2", "describe-target-health")]["TargetHealthDescriptions"][0]
    health["Target"]["Id"] = instance
    host = client.responses[("ec2", "describe-instances")]["Reservations"][0]["Instances"][0]
    host["InstanceId"] = instance
    monkeypatch.setenv("HML_TOPOLOGY", "legacy")
    topology = hml_context.discover(client)
    assert topology["asg"] is None
    ssm = client.responses[("ssm", "describe-instance-information")]["InstanceInformationList"][0]
    ssm["InstanceId"] = instance
    assert hml_context.online_instance(client, topology) == instance
    assert hml_context.historical_topology(client, {"instance_ids": [instance]}, topology)["instances"] == [host]
    with pytest.raises(ValueError, match="fora do escopo"):
        hml_context.historical_topology(client, {"instance_ids": ["i-99999999999999999"]}, topology)


def test_historical_manifest_rejects_invalid_ids():
    client = FixtureAws()
    topology = hml_context.discover(client, "current")
    with pytest.raises(ValueError, match="IDs de instância"):
        hml_context.historical_topology(client, {"instance_ids": ["bad-id"]}, topology)


def test_aws_call_sanitizes_errors_before_exposing_them(monkeypatch):
    response = subprocess.CompletedProcess(["aws"], 1, "", "token=fixture-sensitive-value")
    monkeypatch.setattr(hml_context.subprocess, "run", Mock(return_value=response))
    with pytest.raises(RuntimeError, match="omitido") as exc:
        hml_context.Aws().call("fixture", "list")
    assert "fixture-sensitive-value" not in str(exc.value)


def test_pagination_stops_when_token_is_missing(monkeypatch):
    client = hml_context.Aws()
    pages = Mock(side_effect=[{"Items": [{"id": 1}], "NextToken": "next"}, {"Items": [{"id": 2}]}])
    monkeypatch.setattr(client, "call", pages)
    assert list(client.pages("fixture", "list", "Items")) == [{"id": 1}, {"id": 2}]
    assert pages.call_args.kwargs["next_token"] == "next"


@pytest.mark.parametrize(
    "responses, status, error",
    [
        (
            [
                RuntimeError("InvocationDoesNotExist"),
                {"Status": "Pending"},
                {"Status": "Success", "StandardOutputContent": "{}"},
            ],
            "ok",
            None,
        ),
        ([RuntimeError("acesso negado")], "error", "acesso negado"),
        ([{"Status": "TimedOut", "StandardErrorContent": "prazo excedido"}], "error", "prazo excedido"),
        ([], "unavailable", None),
    ],
)
def test_host_polling_outcomes(monkeypatch, responses, status, error):
    client = Mock()
    client.call.side_effect = [{"Command": {"CommandId": "fixture"}}, *responses]
    clock = Mock(side_effect=[0, *([1] * len(responses)), 36])
    monkeypatch.setattr(hml_hosts, "time", Mock(monotonic=clock))
    topology = {"instances": [{"InstanceId": "i-fixture"}]}
    result = hml_hosts.inspect_host(client, topology, "i-fixture", NOW, NOW)
    assert result["status"] == status
    assert result.get("error") == error


def test_tunnel_cleans_up_timeout_and_absent_session(monkeypatch):
    process = Mock(pid=123, wait=Mock(side_effect=[subprocess.TimeoutExpired("aws", 5), 0]))
    launch = Mock(return_value=process)
    kill = Mock(side_effect=[ProcessLookupError(), None])
    socket = MagicMock()
    socket.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 12345)
    monkeypatch.setattr(ec2_smoke, "socket", Mock(socket=Mock(return_value=socket)))
    monkeypatch.setattr(ec2_smoke, "subprocess", Mock(Popen=launch, TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(ec2_smoke.os, "killpg", kill)
    monkeypatch.setattr(ec2_smoke, "discover", Mock(return_value={"region": "us-east-1", "ssm_port": 8083}))
    monkeypatch.setattr(ec2_smoke, "online_instance", Mock(return_value="i-fixture"))
    monkeypatch.setattr(ec2_smoke, "wait_for_tunnel", Mock())
    execute = Mock(return_value=7)
    assert ec2_smoke.run_tunnel_smoke("k6", [], execute=execute) == 7
    execute.assert_called_once_with("k6", "http://127.0.0.1:12345", [], "smoke")
    assert [call.args for call in kill.call_args_list] == [(123, signal.SIGTERM), (123, signal.SIGKILL)]
    ec2_smoke.subprocess.run.assert_not_called()


def test_ec2_cli_delegates_to_hml_runner(monkeypatch):
    execute = Mock(return_value=12)
    monkeypatch.setattr(run_hml, "main", execute)
    monkeypatch.setattr(sys, "argv", ["ec2", "--scenario", "stress"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(OPS / "ec2_smoke.py"), run_name="__main__")
    assert exc.value.code == 12
    execute.assert_called_once_with(["--target", "hml_ec2_direct", "--scenario", "stress"])


@pytest.mark.parametrize(
    "target, url, mode, error, resolved_url",
    [
        ("hml_classic_elb", "", "current", "exige", None),
        ("hml_alb", "https://example.invalid", "current", "destino validado", None),
        ("hml_alb", "", "legacy", None, "http://alb.example.invalid"),
    ],
)
def test_runner_validates_route_and_resolves_legacy_alb(monkeypatch, target, url, mode, error, resolved_url):
    execute = Mock(return_value=0)
    monkeypatch.setattr(run_hml, "invoke", execute)
    args = argparse.Namespace(k6_args=[], target=target, target_url=url, scenario="smoke")
    manifest = {"run_id": "fixture"}
    topology = {"mode": mode, "alb": {"DNSName": "alb.example.invalid"}}
    if error:
        with pytest.raises(ValueError, match=error):
            run_hml.run(args, topology, manifest, Mock())
        execute.assert_not_called()
    else:
        assert run_hml.run(args, topology, manifest, Mock()) == 0
        assert manifest["target_url"] == resolved_url
        assert "TARGET_URL=" + resolved_url in execute.call_args.args[1]


@pytest.mark.parametrize(
    "file, args, module, attribute, interrupt, code, diagnostic",
    [
        ("run_hml", ["--scenario", "inexistente"], None, "", False, 1, "Cenário não reconhecido"),
        ("run_hml", [], hml_context, "discover", True, 130, ""),
        ("recon_hml", [], hml_context, "discover", False, 1, "Recon HML interrompido"),
        ("hml_telemetry", ["--interval", "0"], None, "", False, 1, "intervalo deve ser positivo"),
        ("hml_telemetry", [], hml_context, "discover", True, None, "Monitoramento encerrado"),
        ("diagnose_hml", ["--run", "manifesto-inexistente"], None, "", False, 1, "Diagnóstico interrompido"),
    ],
)
def test_hml_entrypoint_failures(monkeypatch, capsys, file, args, module, attribute, interrupt, code, diagnostic):
    monkeypatch.setattr(sys, "argv", [file, *args])
    if module:
        monkeypatch.setattr(
            module, attribute, Mock(side_effect=KeyboardInterrupt if interrupt else RuntimeError("falha"))
        )
    if code is None:
        runpy.run_path(str(OPS / f"{file}.py"), run_name="__main__")
    else:
        with pytest.raises(SystemExit) as exc:
            runpy.run_path(str(OPS / f"{file}.py"), run_name="__main__")
        assert exc.value.code == code
    output = capsys.readouterr()
    assert diagnostic in output.out + output.err


def test_importing_sentinel_has_no_exec_side_effect(monkeypatch):
    execute = Mock()
    monkeypatch.setattr("os.execv", execute)
    runpy.run_path(str(OPS / "sentinel_watch.py"), run_name="sentinel_import")
    execute.assert_not_called()


def test_diagnostic_reports_failed_signals_and_ignores_other_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnose_hml, "ROOT", tmp_path)
    manifest = {"run_id": "r1", "exit_code": 1}
    assert diagnose_hml.k6_results(manifest) == []
    directory = tmp_path / "reports"
    directory.mkdir()
    (directory / "summary-other.json").write_text('{"scenario":{"run_id":"other"}}')
    assert diagnose_hml.k6_results(manifest) == []
    assert "indisponível" in diagnose_hml.findings(manifest, {"status": "error"})[0]
    assert "terminou com erro" in diagnose_hml.findings(manifest, {"status": "ok", "data": []})[0]
    metrics = {
        "edge_transport_drop": {"values": {"count": 1}},
        "gateway_timeout_504": {"values": {"count": 1}},
        "checks": {"values": {"fails": 1}},
        "checks{check:no_prod_redirect}": {"thresholds": {"rate==1": {"ok": False}}},
        "http_req_duration": {"thresholds": {"p95<200": {"ok": True}}},
    }
    (directory / "summary-r1.json").write_text(json.dumps({"scenario": {"run_id": "r1"}, "metrics": metrics}))
    results = diagnose_hml.k6_results(manifest)
    findings = diagnose_hml.findings(manifest, {"status": "ok", "data": results})
    assert len(findings) == 4
    assert any("504" in item for item in findings)
    assert any("transporte" in item for item in findings)
    assert any("Redirecionamento" in item for item in findings)
    assert any("checks funcionais" in item for item in findings)


@pytest.mark.parametrize(
    "field, value, error", [("account", "outra", "conta e região"), ("alb_arn", "outro", "ALB"), ("", "", None)]
)
def test_diagnostic_validates_manifest_and_accepts_absent_azion(monkeypatch, tmp_path, field, value, error):
    monkeypatch.setattr(sys, "argv", ["diagnose", "--run", "fixture"])
    topology = {"account": "local", "region": "local", "alb": {"LoadBalancerArn": "fixture"}, "instances": []}
    manifest = {
        "account": "local",
        "region": "local",
        "alb_arn": "fixture",
        "run_id": "local",
        "topology_mode": "current",
        "status": "passed",
        "exit_code": 0,
        "instance_ids": [],
    }
    if field:
        manifest[field] = value
    monkeypatch.setattr(diagnose_hml, "load_window", lambda *_: (NOW, NOW, manifest))
    monkeypatch.setattr(diagnose_hml, "discover", lambda *_: topology)
    if error:
        with pytest.raises(ValueError, match=error):
            diagnose_hml.main()
    else:
        monkeypatch.setattr(diagnose_hml, "ROOT", tmp_path)
        monkeypatch.setattr(diagnose_hml, "historical_topology", lambda *_: topology)
        monkeypatch.setattr(
            diagnose_hml,
            "collect",
            lambda *_, **__: {"alb_access_logs": {"status": "unavailable"}, "traces": {"status": "unavailable"}},
        )
        diagnose_hml.main()
        result = json.loads((tmp_path / "reports/runs/local-diagnostico.json").read_text())
        assert result["azion"]["status"] == "unavailable"
        assert "indisponível" in result["findings"][0]
