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
