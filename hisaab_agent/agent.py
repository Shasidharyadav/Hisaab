"""ADK planning scaffold. Does not execute financial writes."""
import os
from google.adk.agents import Agent
def propose_sale_workflow(customer_id:str, product_ids:list[str])->dict:
    """Propose an ordered workflow for a sale. Does not read or write financial data."""
    return {'customer_id':customer_id,'product_ids':product_ids,'steps':['resolve_customer','resolve_catalogue','check_stock','prepare_validated_draft','request_owner_confirmation','commit_via_policy_service','evaluate_reorder_event'],'status':'proposal_only'}
root_agent=Agent(name='hisaab_planner',model=os.getenv('GEMINI_PLANNER_MODEL','gemini-3.5-flash'),description='Governed business workflow planner',instruction='Plan using registered tools only. Clarify unknown entities; never claim a transaction was committed. A separate authenticated execution service must validate and commit approved drafts.',tools=[propose_sale_workflow])
