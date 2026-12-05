"""Real ADK and Gen AI SDK declaration checks without provider network calls."""
import pytest

pytest.importorskip('google.adk')
from google.adk.tools import AgentTool, FunctionTool
from google.genai import types

from app.core import Store
from app.live import live_declarations
from hisaab_agent.agent import make_agent
from hisaab_agent.tools import INTERACTIVE_TOOLS, ToolRegistry


def test_interactive_agent_and_live_share_scoped_declarations(tmp_path, monkeypatch):
    monkeypatch.setenv('GEMINI_PLANNER_MODEL', 'gemini-3.5-flash-lite')
    store = Store(tmp_path / 'adk.sqlite3')
    agent = make_agent(ToolRegistry(store))
    assert agent.name == 'hisaab_orchestrator'
    assert all(isinstance(tool, FunctionTool) and not isinstance(tool, AgentTool) for tool in agent.tools)
    live_tools = live_declarations(ToolRegistry(store), 'gemini-3.8-live')
    assert all(tool.behavior == types.Behavior.BLOCKING for tool in live_tools)
    alternate_tools = live_declarations(ToolRegistry(store), 'alternate-live-model')
    assert all(tool.behavior is None for tool in alternate_tools)
    for declarations in ([tool._get_declaration() for tool in agent.tools], live_tools):
        assert tuple(declaration.name for declaration in declarations) == INTERACTIVE_TOOLS
        assert all('commit' not in declaration.name for declaration in declarations)
        sale = next(declaration for declaration in declarations if declaration.name == 'prepare_sale_by_name')
        assert sale.parameters.required == ['items']
        assert sale.parameters.properties['items'].items.required == ['name', 'quantity', 'unit']

    read_only = make_agent(ToolRegistry(store, read_only=True))
    assert all(not tool.name.startswith('prepare_') for tool in read_only.tools)


def test_tool_declaration_size_inventory(tmp_path, monkeypatch, capsys):
    """Offline wire-size inventory, not measured provider token usage."""
    import json
    from hisaab_agent.agent import POLICY
    monkeypatch.setenv('GEMINI_PLANNER_MODEL', 'gemini-3.5-flash-lite')
    store=Store(tmp_path/'schema-size.sqlite3')
    owner=ToolRegistry(store)
    read_only=ToolRegistry(store,read_only=True)
    def size(registry):
        declarations=live_declarations(registry,'gemini-3.8-live')
        payload=[d.model_dump(mode='json',exclude_none=True) for d in declarations]
        return len(json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
    owner_bytes=size(owner)
    readonly_bytes=size(read_only)
    assert 0<readonly_bytes<owner_bytes
    print(json.dumps({'policy_utf8_bytes':len(POLICY.encode('utf-8')),
                      'owner_declarations_utf8_bytes':owner_bytes,
                      'readonly_declarations_utf8_bytes':readonly_bytes}))
    assert 'owner_declarations_utf8_bytes' in capsys.readouterr().out
