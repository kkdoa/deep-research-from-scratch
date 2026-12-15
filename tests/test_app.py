"""Web API and WebSocket tests with deterministic models."""

from __future__ import annotations

import dataclasses
import json

from fastapi.testclient import TestClient

from deep_research_from_scratch import config
from deep_research_from_scratch.app import app

SESSION = "00000000-0000-4000-8000-000000000001"


def test_index_and_health(report_dir, monkeypatch):
    monkeypatch.setattr(
        config, "settings", dataclasses.replace(config.settings, output_dir=report_dir)
    )
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "Deep Research" in page.text
        assert 'id="stop-button"' in page.text
        assert 'id="scroll-latest"' in page.text
        assert 'id="report-modal"' in page.text
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/vendor/marked.min.js").status_code == 200

        health = client.get("/api/health")
        assert health.status_code == 200
        payload = health.json()
        assert payload["status"] == "ok"
        assert payload["config"]["search_provider"] in {"tavily", "duckduckgo"}
        assert "warnings" in payload["config"]


def test_websocket_research_streams_report(report_dir, monkeypatch, fake_models, fake_search):
    monkeypatch.setattr(
        config, "settings", dataclasses.replace(config.settings, output_dir=report_dir)
    )
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/research?session_id={SESSION}") as socket:
            hello = socket.receive_json()
            assert hello["type"] == "session"
            assert hello["session_id"] == SESSION
            assert "config" in hello

            socket.send_json(
                {"type": "message", "content": "Research the test topic"}
            )
            events = []
            while True:
                event = socket.receive_json()
                events.append(event)
                if event["type"] == "done":
                    break

        types = [event["type"] for event in events]
        assert "status" in types
        assert "report" in types
        report_event = next(event for event in events if event["type"] == "report")
        assert "Test Research Report" in report_event["report"]
        assert report_event["saved_file"]
        assert report_event["saved_file"].endswith(".md")
        assert (report_dir / report_event["saved_file"]).exists()

        report_list = client.get("/api/reports").json()["reports"]
        assert report_list
        download = client.get(f"/api/reports/{report_list[0]['markdown_file']}")
        assert download.status_code == 200
        assert "Test Research Report" in download.text


def test_websocket_rejects_oversized_message(report_dir, monkeypatch, fake_models, fake_search):
    monkeypatch.setattr(
        config, "settings", dataclasses.replace(config.settings, output_dir=report_dir)
    )
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/research?session_id={SESSION}") as socket:
            socket.receive_json()
            socket.send_json({"type": "message", "content": "x" * 8001})
            event = socket.receive_json()
            assert event["type"] == "error"
            assert "8000" in event["message"]


def test_websocket_cancels_running_research(
    report_dir, monkeypatch, fake_models, fake_search, slow_supervisor
):
    monkeypatch.setattr(
        config, "settings", dataclasses.replace(config.settings, output_dir=report_dir)
    )
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/research?session_id={SESSION}") as socket:
            socket.receive_json()
            socket.send_json({"type": "message", "content": "Research something slow"})

            started = []
            while True:
                event = socket.receive_json()
                started.append(event)
                if (
                    event.get("type") == "status"
                    and "研究主管" in event.get("label", "")
                ):
                    break
                assert event["type"] not in {"done", "error", "cancelled", "report"}

            socket.send_json({"type": "cancel"})
            while True:
                event = socket.receive_json()
                if event["type"] in {"cancelled", "done", "error", "report"}:
                    break

            assert event["type"] == "cancelled"
            assert event["message"]

            # A cancelled run must not accept a new turn on the same thread.
            socket.send_json({"type": "message", "content": "Try again"})
            error = socket.receive_json()
            assert error["type"] == "error"
            assert "尚未完成" in error["message"]


def _read_until_done(socket) -> list[dict]:
    events = []
    while True:
        event = socket.receive_json()
        events.append(event)
        if event["type"] == "done":
            return events


def test_websocket_clarifies_resumes_and_restores(
    report_dir, monkeypatch, fake_models, fake_search
):
    fake_models["scope"].clarify_once = True
    monkeypatch.setattr(
        config, "settings", dataclasses.replace(config.settings, output_dir=report_dir)
    )
    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/research?session_id={SESSION}") as socket:
            socket.receive_json()
            socket.send_json({"type": "message", "content": "Research something broad"})
            first_events = _read_until_done(socket)
            clarification = next(
                event for event in first_events if event["type"] == "clarification"
            )
            assert "clarify" in clarification["message"].lower()
            assert first_events[-1]["outcome"] == "clarification"
            assert not any(event["type"] == "report" for event in first_events)

            socket.send_json(
                {"type": "message", "content": "Focus on primary sources"}
            )
            second_events = _read_until_done(socket)
            report = next(event for event in second_events if event["type"] == "report")
            assert "Test Research Report" in report["report"]
            assert report["query"] == "Research something broad"
            assert second_events[-1]["outcome"] == "completed"
            sidecar = json.loads(
                (report_dir / report["saved_file"]).with_suffix(".json").read_text(
                    encoding="utf-8"
                )
            )
            assert sidecar["query"] == "Research something broad"

        with client.websocket_connect(f"/ws/research?session_id={SESSION}") as socket:
            session_event = socket.receive_json()
            assert session_event["type"] == "session"
            restored = socket.receive_json()
            assert restored["type"] == "restore"
            assert restored["complete"] is True
            assert "Test Research Report" in restored["report"]
            assert len(restored["messages"]) >= 3
