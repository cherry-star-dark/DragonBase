from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
    matches = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name]
    assert len(matches) == 1, f"Se esperaba una sola función {name}."
    return matches[0]  # type: ignore[return-value]


def test_studio_route_keeps_runtime_context_out_of_fastapi_request_contract():
    source = (ROOT / "app/main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    route = _function(tree, "request_secure_project_report")
    parameter_names = [arg.arg for arg in route.args.args + route.args.kwonlyargs]
    assert "runtime_context" not in parameter_names
    assert "authorization" in parameter_names


def test_internal_secure_report_handler_accepts_and_forwards_runtime_context():
    source = (ROOT / "app/main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    handler = _function(tree, "_request_secure_project_report")
    kwonly_names = [arg.arg for arg in handler.args.kwonlyargs]
    assert "runtime_context" in kwonly_names

    calls = [node for node in ast.walk(handler) if isinstance(node, ast.Call)]
    generate_calls = [node for node in calls if isinstance(node.func, ast.Name) and node.func.id == "_generate_project_report"]
    assert len(generate_calls) == 1
    assert any(keyword.arg == "runtime_context" and isinstance(keyword.value, ast.Name) and keyword.value.id == "runtime_context"
               for keyword in generate_calls[0].keywords)

    source_text = ast.get_source_segment(source, handler) or ""
    assert 'runtime_context.get("user_email")' in source_text
    assert "audit_actor_type" in source_text and "audit_actor_id" in source_text


def test_public_endpoint_calls_the_internal_context_aware_handler():
    source = (ROOT / "app/extended.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    public_calls = [node for node in calls if isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_request_secure_project_report"]
    assert public_calls
    assert any(keyword.arg == "runtime_context" and isinstance(keyword.value, ast.Name) and keyword.value.id == "context"
               for call in public_calls for keyword in call.keywords)
    assert "core.request_secure_project_report(project_id, payload, runtime_context=context)" not in source


def test_duplicate_report_mailbox_is_rejected_before_smtp_preflight():
    source = (ROOT / "app/main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    handler = _function(tree, "_request_secure_project_report")
    source_text = ast.get_source_segment(source, handler) or ""
    assert "if owner_email == recipient_email:" in source_text
    assert source_text.index("if owner_email == recipient_email:") < source_text.index("_report_smtp_ready()")
