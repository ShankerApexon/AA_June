import os
import sys
from typing import Dict, Any, TypedDict

from langgraph.graph import END, StateGraph
from logger import putlog
from services.langgraph_agents_updated.agent_config import RETRY_COUNT

# Import Agents & State
from services.langgraph_agents_updated.workflow_state import WorkflowStateTypedDict
from services.langgraph_agents_updated import (
    agent_ui_reader,
    agent_test_generator,
    agent_test_executor,
    agent_reporter,
    agent_script_evaluator
)

log = putlog("LangGraphWorkflowUpdated")

# --- Wrappers to match Graph signature ---

async def call_ui_reader(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    workflow_state = state.get("workflow_state")
    try:
        if workflow_state:
            workflow_state.start_agent_execution("ui_reader")
        output = await agent_ui_reader.process_ui_reader(state)
        if workflow_state and output:
            if output.get("status") == "failed":
                workflow_state.mark_agent_failed("ui_reader", output.get("error", "Unknown error"))
            else:
                workflow_state.update_agent_output("ui_reader", output)
        return output
    except Exception as e:
        if workflow_state:
            workflow_state.mark_agent_failed("ui_reader", str(e))
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed"})
        return updated_state

async def call_generator(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {}
    workflow_state = state.get("workflow_state")
    try:
        if workflow_state:
            workflow_state.start_agent_execution("generator")
        output = await agent_test_generator.process_test_generator(state)
        if workflow_state and output:
            if output.get("status") == "failed":
                workflow_state.mark_agent_failed("generator", output.get("error", "Unknown error"))
            else:
                workflow_state.update_agent_output("generator", output)
        return output
    except Exception as e:
        if workflow_state:
            workflow_state.mark_agent_failed("generator", str(e))
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed"})
        return updated_state

async def call_evaluator(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {}
    workflow_state = state.get("workflow_state")
    try:
        if workflow_state:
            workflow_state.start_agent_execution("script_evaluator")
        output = await agent_script_evaluator.process_script_evaluator(state)
        if workflow_state and output:
            if output.get("status") == "failed":
                workflow_state.mark_agent_failed("script_evaluator", output.get("error", "Unknown error"))
            else:
                workflow_state.update_agent_output("script_evaluator", output)
        return output
    except Exception as e:
        if workflow_state:
            workflow_state.mark_agent_failed("script_evaluator", str(e))
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed"})
        return updated_state

async def call_executor(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {} # Pass through failure
    try:
        output = await agent_test_executor.process_test_executor(state)
        return output
    except Exception as e:
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed"})
        return updated_state

async def call_reporter(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {}
    workflow_state = state.get("workflow_state")
    try:
        if workflow_state:
            workflow_state.start_agent_execution("reporter")
        output = await agent_reporter.process_reporter(state)
        if workflow_state and output:
            if output.get("status") == "failed":
                workflow_state.mark_agent_failed("reporter", output.get("error", "Unknown error"))
            else:
                workflow_state.update_agent_output("reporter", output)
        return output
    except Exception as e:
        if workflow_state:
            workflow_state.mark_agent_failed("reporter", str(e))
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed"})
        return updated_state

# --- Graph Definition ---

def build_updated_workflow(agents: list = None) -> StateGraph:
    workflow = StateGraph(WorkflowStateTypedDict)
    # import pdb; pdb.set_trace()
    
    # Define available nodes
    all_nodes = {
        "ui_reader": call_ui_reader,
        "generator": call_generator,
        "script_evaluator": call_evaluator,
        "executor": call_executor,
        "reporter": call_reporter
    }
    
    # Default flow if no agents specified
    if not agents:
        agents = ["ui_reader", "generator", "script_evaluator", "executor", "reporter"]
        
    log.info(f"Building workflow with agents: {agents}")
    
    # Filter valid agents and Add Nodes
    active_agents = []
    for agent_name in agents:
        if agent_name in all_nodes:
            workflow.add_node(agent_name, all_nodes[agent_name])
            active_agents.append(agent_name)
        else:
            log.warning(f"Unknown agent: {agent_name}. Skipping.")

    if not active_agents:
        log.error("No valid agents found for workflow.")
        return workflow

    # Set Entry Point
    workflow.set_entry_point(active_agents[0])
    
    # Add Edges dynamically
    for i in range(len(active_agents)):
        current_agent = active_agents[i]
        next_agent = active_agents[i+1] if i + 1 < len(active_agents) else END
        
        # Special Case: script_evaluator (Conditional Edge)
        if current_agent == "script_evaluator":
            # Logic: If failed & retries < 1 -> generator (if exists). Else -> next_agent.
            
            def check_evaluator_status(state: WorkflowStateTypedDict):
                status = state.get("status")
                retry_count = state.get("retry_count", 0)
                
                # Check for failure loop
                if status == "evaluator_failed" and retry_count < RETRY_COUNT:
                     return "retry"
                return "next"

            # Define mapping
            edge_mapping = { "next": next_agent }
            
            # Only add retry path if generator is actually in the active workflow
            if "generator" in active_agents:
                edge_mapping["retry"] = "generator"
            else:
                 # If generator not present, fallback to next (or END)
                 edge_mapping["retry"] = next_agent

            workflow.add_conditional_edges(
                current_agent,
                check_evaluator_status,
                edge_mapping
            )
            
        else:
            # Standard sequential edge
            workflow.add_edge(current_agent, next_agent)

    return workflow

def get_workflow_app(agents: list = None):
    # If agents allow dynamic reconstruction, we might need to bypass caching
    # or cache based on agents list. For simplicity in this context, 
    # if agents is provided, we rebuild.
    if agents:
        # Dynamic build
        workflow = build_updated_workflow(agents)
        return workflow.compile()
    return build_updated_workflow().compile()
