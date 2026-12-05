"""Invariant: a child stopped mid-work reports what it HAD so far. The loop's ``final_response`` for an
interrupted turn is the placeholder ``"Operation interrupted."`` (also appended as the closing assistant row);
the parent-visible entry must carry the child's last real assistant text as ``summary`` and keep the
placeholder as ``error`` — never a partial result that reads as an empty stop. See #114456.
"""
from types import SimpleNamespace

from tools.delegate_tool_child_run import _SchemaOutcome, _build_result_entry


def test_interrupted_child_entry_carries_its_partial_output():
    messages = [
        {"role": "user", "content": "kickoff"},
        {"role": "assistant", "content": [{"type": "text", "text": "Audited 3 of 7 modules; two findings so far."}],
         "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "terminal", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "[Command interrupted]"},
        {"role": "assistant", "content": "Operation interrupted."},
    ]
    result = {"final_response": "Operation interrupted.", "messages": messages, "api_calls": 2,
              "completed": False, "interrupted": True}
    child = SimpleNamespace(model="m", session_estimated_cost_usd=0.0, session_cost_status="unknown",
                            session_prompt_tokens=1, session_completion_tokens=1, _delegate_role="leaf")

    entry = _build_result_entry(child, result, 0, 12.5, _SchemaOutcome(None, None, [], 0))

    assert entry["status"] == entry["exit_reason"] == "interrupted"
    assert entry["summary"] == "Audited 3 of 7 modules; two findings so far."
    assert entry["error"] == "Operation interrupted."


def test_interrupted_child_without_partial_output_clears_placeholder_summary():
    messages = [
        {"role": "user", "content": "kickoff"},
        {"role": "assistant", "content": "Operation interrupted."},
    ]
    result = {"final_response": "Operation interrupted.", "messages": messages, "api_calls": 1,
              "completed": False, "interrupted": True}
    child = SimpleNamespace(model="m", session_estimated_cost_usd=0.0, session_cost_status="unknown",
                            session_prompt_tokens=1, session_completion_tokens=1, _delegate_role="leaf")

    entry = _build_result_entry(child, result, 0, 2.0, _SchemaOutcome(None, None, [], 0))

    assert entry["status"] == entry["exit_reason"] == "interrupted"
    assert entry["summary"] == ""
    assert entry["error"] == "Operation interrupted."


def test_interrupted_notification_frames_partial_output_as_incomplete():
    from tools.process_registry_notifications import format_process_notification

    single = format_process_notification({
        "type": "async_delegation",
        "delegation_id": "d-int-1",
        "goal": "audit repo",
        "status": "interrupted",
        "error": "Operation interrupted.",
        "summary": "Audited 3 of 7 modules; two findings so far.",
        "dispatched_at": 1000.0,
        "completed_at": 1012.0,
    })
    assert "[ASYNC DELEGATION INTERRUPTED — d-int-1]" in single
    assert "[INCOMPLETE / PARTIAL OUTPUT" in single
    assert "--- partial output before interruption ---" in single
    assert "Audited 3 of 7 modules; two findings so far." in single
    assert "--- end partial output ---" in single

    batch = format_process_notification({
        "type": "async_delegation",
        "delegation_id": "d-int-batch",
        "is_batch": True,
        "goals": ["task a"],
        "results": [{"task_index": 0, "status": "interrupted", "error": "Operation interrupted.",
                     "summary": "Halfway through task a."}],
        "dispatched_at": 1000.0,
        "completed_at": 1012.0,
    })
    assert "[INCOMPLETE / PARTIAL OUTPUT" in batch
    assert "--- partial output before interruption ---" in batch
    assert "Halfway through task a." in batch
    assert "--- end partial output ---" in batch
