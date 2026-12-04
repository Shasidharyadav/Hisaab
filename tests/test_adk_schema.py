"""Real ADK SDK construction and tool schema smoke test; no provider network calls."""
import pytest
pytest.importorskip('google.adk')
from google.adk.tools import AgentTool,FunctionTool
from app.core import Store
from hisaab_agent.tools import ToolRegistry
from hisaab_agent.agent import make_agent
def test_actual_adk_agents_construct(tmp_path,monkeypatch):
    monkeypatch.setenv('GEMINI_PLANNER_MODEL','gemini-2.5-flash')
    s=Store(tmp_path/'adk.sqlite3')
    root=make_agent(ToolRegistry(s))
    assert root.name=='hisaab_orchestrator'
    specialists=[x for x in root.tools if isinstance(x,AgentTool)]
    assert len(specialists)==9
    # Generate provider declarations now, not on the first real cloud request.
    for obj in [root]+[x.agent for x in specialists]:
        for tool in obj.tools:
            t=tool if isinstance(tool,AgentTool) else FunctionTool(func=tool)
            decl=t._get_declaration()
            assert decl is not None and decl.name
            assert 'commit' not in decl.name
