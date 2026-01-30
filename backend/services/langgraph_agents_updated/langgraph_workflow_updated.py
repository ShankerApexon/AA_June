import os
import sys
from typing import Dict, Any, TypedDict

from langgraph.graph import END, StateGraph
from logger import putlog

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
    try:
        output = await agent_ui_reader.process_ui_reader(state)
        return {
            "locator_map": output.get("locator_map", {}),
            "page_snapshot": output.get("page_snapshot", ""),
            "current_agent": "ui_reader",
            "status": "ui_reader_completed"
        }
    except Exception as e:
        return {"error": str(e), "status": "failed"}

async def call_generator(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {}
    try:
        output = await agent_test_generator.process_test_generator(state)
        # return strict part of state to update
        return {
            "agent_generator_output": output,
            "current_agent": "generator",
            "status": "generator_completed"
        }
    except Exception as e:
        return {"error": str(e), "status": "failed"}

async def call_evaluator(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {}
    try:
        output = await agent_script_evaluator.process_script_evaluator(state)
        return {
            "agent_evaluator_output": output,
            "current_agent": "script_evaluator",
            "status": output.get("status", "evaluator_completed")
        }
    except Exception as e:
        return {"error": str(e), "status": "failed"}

async def call_executor(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {} # Pass through failure
    try:
        output = await agent_test_executor.process_test_executor(state)
        
        status = output.get("status", "executor_completed")
        test_execution_errors = output.get("test_execution_errors", [])
        
        return {
            "agent_executor_output": output,
            "current_agent": "executor",
            "status": status,
            "test_execution_errors": test_execution_errors
        }

    except Exception as e:
        return {"error": str(e), "status": "failed"}

async def call_reporter(state: WorkflowStateTypedDict) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return {}
    try:
        output = await agent_reporter.process_reporter(state)
        # Map to legacy "agent5_output" if needed, or just new keys
        return {
            "agent_reporter_output": output,
            "zip_data": output.get("zip_data"),
            "current_agent": "reporter",
            "status": "completed"
        }
    except Exception as e:
        return {"error": str(e), "status": "failed"}

# --- Graph Definition ---

# --- Graph Definition ---

def build_updated_workflow(agents: list = None) -> StateGraph:
    workflow = StateGraph(WorkflowStateTypedDict)
    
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
            # Logic: If failed & retries < 3 -> generator (if exists). Else -> next_agent.
            
            def check_evaluator_status(state: WorkflowStateTypedDict):
                status = state.get("status")
                retry_count = state.get("retry_count", 0)
                
                # Check for failure loop
                if status == "evaluator_failed" and retry_count < 3:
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
