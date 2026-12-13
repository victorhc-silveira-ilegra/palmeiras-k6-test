"""Cobre coleta, correlação e apresentação com dados e dependências locais."""

import datetime as dt
import gzip
import io
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/operations"))

import hml_logs
import hml_telemetry
from hml_context import CONFIG

START = dt.datetime(2026, 12, 11, 12, tzinfo=dt.timezone.utc)
END = START + dt.timedelta(minutes=15)
TOPOLOGY = {
    "mode": "current",
    "account": CONFIG["account"],
    "region": CONFIG["region"],
    "alb": {"LoadBalancerArn": "arn:fixture:loadbalancer/app/alb/ref", "LoadBalancerName": "fixture"},
    "instances": [{"InstanceId": "i-fixture"}],
    "rds_cluster": "fixture-db",
}


@pytest.mark.parametrize(
    "line",
    [
        'http 2026-12-11T12:04:00Z fixture 127.0.0.1:20 127.0.0.1:80 0 0 0 200 200 0 0 "GET /path',
        'http bad-time fixture 127.0.0.1:20 127.0.0.1:80 0 0 0 200 200 0 0 "GET /path" agent',
        'http 2026-12-11T12:04:00Z fixture 127.0.0.1:20 127.0.0.1:80 0 0 0 200 200 0 0 "-" agent',
    ],
)
def test_alb_parser_discards_malformed_records(line):
    assert hml_logs.parse_alb(line, START, END) is None


def test_delivery_requires_timestamp():
    assert not hml_logs.overlaps_delivery("unversioned.gz", START, END)


@pytest.mark.parametrize(
    "mode, status", [("disabled", "unavailable"), ("pending", "no_data"), ("ok", "ok"), ("failed", "error")]
)
def test_alb_log_delivery_handles_pagination_and_cleanup(monkeypatch, mode, status):
    client = Mock()
    attrs = {"Key": "access_logs.s3.enabled", "Value": "false" if mode == "disabled" else "true"}
    known_key = "app.alb.ref_20261211T1215Z_fixture.log.gz"
    attrs_response = {"Attributes": [attrs, {"Key": "access_logs.s3.bucket", "Value": "fixture"}]}
    if mode in ("ok", "failed"):
        client.call.side_effect = [
            attrs_response,
            {"Contents": [{"Key": known_key}], "NextContinuationToken": "next"},
            {"Contents": [{"Key": "unrelated_20261211T1215Z.log.gz"}]},
        ]
    else:
        client.call.side_effect = [attrs_response, {}]
    line = 'http 2026-12-11T12:04:00Z fixture 127.0.0.1:20 127.0.0.1:80 0 0 0 200 200 0 0 "GET /path" agent'
    output = io.BytesIO(gzip.compress(f"discard\n{line}\n".encode()))
    process = Mock(
        stdout=output,
        wait=Mock(return_value=int(mode == "failed")),
        poll=Mock(return_value=None if mode == "failed" else 0),
    )
    launch = Mock(return_value=process)
    monkeypatch.setattr(hml_logs.subprocess, "Popen", launch)
    result = hml_logs.alb_logs(client, TOPOLOGY, START, END)
    assert result["status"] == status
    if mode in ("ok", "failed"):
        assert client.call.call_args.kwargs["continuation_token"] == "next"
        launch.assert_called_once()
    else:
        launch.assert_not_called()
    if mode == "ok":
        assert result["data"]["objects_read"] == 1
        assert result["data"]["records"][0]["path"] == "/path"
        process.terminate.assert_not_called()
    if mode == "failed":
        process.terminate.assert_called_once()
        assert "Falha ao ler" in result["error"]


def test_cloudwatch_without_current_nginx_streams():
    client = Mock()
    client.pages.side_effect = [iter([{"logStreamName": "i-other"}]), iter([]), iter([])]
    records = hml_logs.cloudwatch_logs(client, TOPOLOGY, START, END)
    assert records["nginx_current_instances"] == {"status": "no_data", "data": []}
    assert client.pages.call_count == 3


def test_azion_ignores_missing_and_out_of_window_timestamps(tmp_path):
    path = tmp_path / "azion.json"
    path.write_text(json.dumps([{"path": "/invalid"}, {"timestamp": "2026-12-10T12:00:00Z", "path": "/old"}]))
    result = hml_logs.azion_logs(str(path), START, END, {})
    assert result["status"] == "no_data"
    assert result["data"] == []


@pytest.mark.parametrize("discovery_error", [False, True])
def test_metric_discovery_resolves_dimensions_and_sanitizes_errors(discovery_error):
    client = Mock()
    if discovery_error:
        client.pages.side_effect = RuntimeError("consulta indisponível")
    else:
        client.pages.return_value = [
            {"Dimensions": [{"Name": "InstanceId", "Value": "i-fixture"}, {"Name": "ImageId", "Value": "fixture"}]}
        ]
    client.call.return_value = {
        "Datapoints": [{"Timestamp": "2026-12-11T12:10:00Z"}, {"Timestamp": "2026-12-11T12:05:00Z"}]
    }
    report = hml_telemetry.collect_metrics(client, TOPOLOGY, START, END)
    memory = report["i-fixture_memory"]
    if discovery_error:
        assert memory == {"status": "error", "error": "consulta indisponível"}
    else:
        assert memory["dimensions"] == {"InstanceId": "i-fixture", "ImageId": "fixture"}
        assert [point["Timestamp"] for point in memory["data"]] == ["2026-12-11T12:05:00Z", "2026-12-11T12:10:00Z"]


@pytest.mark.parametrize("include_hosts", [False, True])
def test_collect_includes_alb_access_on_request(monkeypatch, include_hosts):
    monkeypatch.setattr(hml_telemetry, "collect_metrics", Mock(return_value={}))
    monkeypatch.setattr(hml_telemetry, "cloudwatch_logs", Mock(return_value={}))
    monkeypatch.setattr(hml_telemetry, "alb_logs", Mock(return_value={"status": "ok"}))
    monkeypatch.setattr(hml_telemetry, "inspect_host", Mock(return_value={"status": "ok"}))
    report = hml_telemetry.collect(Mock(), TOPOLOGY, START, END, include_hosts=include_hosts)
    assert report["alb_access_logs"] == {"status": "ok"}
    assert ("ec2_ssm" in report) == include_hosts


def test_render_preserves_status_and_available_sources(capsys):
    hml_telemetry.render(
        {
            "topology": TOPOLOGY,
            "start_utc": START.isoformat(),
            "end_utc": END.isoformat(),
            "cw_metrics": {
                "requests": {"status": "ok", "data": [{"Sum": 4}]},
                "memory": {"status": "error", "error": "não coletado"},
            },
            "cw_logs": {"status": "ok"},
        }
    )
    output = capsys.readouterr().out
    assert "requests = [4] (1 amostras)" in output
    assert "memory = error não coletado" in output
    assert "cw_logs" in output
    assert "ec2_ssm" not in output


@pytest.mark.parametrize(
    "updates, minutes, error",
    [
        ({}, 0, "positiva"),
        ({"instance_ids": None}, 15, "produzido pelo controlador"),
        ({"account": "outra"}, 15, "outra conta"),
        ({"region": "outra"}, 15, "outra região"),
        ({"finished_at_utc": "2026-12-10T00:00:00Z"}, 15, "invertida"),
        ({}, 15, None),
    ],
)
def test_window_validates_manifest(tmp_path, updates, minutes, error):
    manifest = {
        "run_id": "dcd0a1b1-c4fb-45d8-b998-b8060bf39e26",
        "account": CONFIG["account"],
        "region": CONFIG["region"],
        "topology_mode": "current",
        "instance_ids": [],
        "alb_arn": TOPOLOGY["alb"]["LoadBalancerArn"],
        "started_at_utc": START.isoformat(),
        "finished_at_utc": END.isoformat(),
    }
    manifest.update(updates)
    if manifest["instance_ids"] is None:
        del manifest["instance_ids"]
    path = tmp_path / "run.json"
    path.write_text(json.dumps(manifest))
    if error:
        with pytest.raises(ValueError, match=error):
            hml_telemetry.load_window(str(path), minutes)
    else:
        assert hml_telemetry.load_window(str(path), minutes) == (START, END, manifest)


def test_watch_cannot_use_historical_manifest(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["telemetry", "--run", "manifest", "--watch"])
    with pytest.raises(ValueError, match="janela histórica"):
        hml_telemetry.main()


@pytest.mark.parametrize("same_alb", [False, True])
def test_historical_collection_disables_live_ssm(monkeypatch, same_alb, capsys):
    manifest = {
        "run_id": "r1",
        "topology_mode": "legacy",
        "alb_arn": TOPOLOGY["alb"]["LoadBalancerArn"] if same_alb else "divergente",
    }
    monkeypatch.setattr(sys, "argv", ["telemetry", "20", "--run", "manifest"])
    monkeypatch.setattr(hml_telemetry, "load_window", Mock(return_value=(START, END, manifest)))
    discovery = Mock(return_value=TOPOLOGY)
    collect = Mock(
        return_value={
            "topology": TOPOLOGY,
            "start_utc": START.isoformat(),
            "end_utc": END.isoformat(),
            "cw_metrics": {},
        }
    )
    monkeypatch.setattr(hml_telemetry, "discover", discovery)
    monkeypatch.setattr(hml_telemetry, "historical_topology", Mock(return_value=TOPOLOGY))
    monkeypatch.setattr(hml_telemetry, "collect", collect)
    if same_alb:
        assert hml_telemetry.main() == 0
        assert discovery.call_args.args[1] == "legacy"
        assert collect.call_args.kwargs == {"include_hosts": False, "include_access": True}
        assert "ec2_ssm" in capsys.readouterr().out
    else:
        with pytest.raises(ValueError, match="ALB do manifesto"):
            hml_telemetry.main()
        collect.assert_not_called()


def test_watch_records_pending_window_before_detecting_504(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["telemetry", "--legacy", "--watch", "--json", "--metrics-only", "--stop-on-504"])
    monkeypatch.setattr(hml_telemetry, "discover", Mock(return_value=TOPOLOGY))
    monkeypatch.setattr(hml_telemetry, "load_window", Mock(return_value=(START, END, None)))
    monkeypatch.setattr(hml_telemetry.time, "sleep", Mock())
    metrics = Mock(
        side_effect=[
            {"alb_elb_504": {"status": "ok", "data": [{"Sum": 0}]}},
            {"alb_elb_504": {"status": "ok", "data": [{"Sum": 1}]}},
        ]
    )
    monkeypatch.setattr(hml_telemetry, "collect_metrics", metrics)
    assert hml_telemetry.main() == 0
    events = [json.loads(entry) for entry in (tmp_path / "reports/live_telemetry_stream.log").read_text().splitlines()]
    assert len(events) == 2
    assert events[-1]["cw_metrics"]["alb_elb_504"]["data"] == [{"Sum": 1}]
    hml_telemetry.time.sleep.assert_called_once_with(5)
