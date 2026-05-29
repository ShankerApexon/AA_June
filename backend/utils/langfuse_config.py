"""
Langfuse Configuration and Integration Utilities

This module provides centralized Langfuse integration for LangChain/LangGraph workflows,
LLM calls, and agent observability.

Usage:
    from utils.langfuse_config import get_langfuse_handler, observe_agent

    # For LangChain LLM calls:
    llm.invoke(messages, config={"callbacks": [get_langfuse_handler()]})

    # For agent functions:
    @observe_agent("generator")
    async def process_generator(state):
        ...
"""

import os
import logging
from typing import Optional, Any, Dict
from functools import wraps

log = logging.getLogger(__name__)

# Suppress Langfuse internal logging to prevent error spam
langfuse_logger = logging.getLogger("langfuse")
langfuse_logger.setLevel(logging.CRITICAL)  # Only show critical errors, suppress warnings/errors

# Try to import Langfuse - gracefully handle if not installed
CallbackHandler = None
observe = None
langfuse_context = None
LANGFUSE_AVAILABLE = False
Langfuse = None

try:
    # Import core Langfuse client
    from langfuse import Langfuse as LangfuseClient
    Langfuse = LangfuseClient

    # Try to import decorators (optional)
    try:
        from langfuse.decorators import observe, langfuse_context
    except Exception:
        pass

    # Try to import LangChain callback (optional - may have compatibility issues)
    try:
        from langfuse.callback import CallbackHandler
    except Exception as e:
        log.info(f"Langfuse CallbackHandler not available (using direct integration instead): {e}")
        CallbackHandler = None

    LANGFUSE_AVAILABLE = True
    log.info("Langfuse package loaded successfully")

except ImportError:
    log.warning("Langfuse not installed. Install with: pip install langfuse")
except Exception as e:
    log.warning(f"Error loading Langfuse: {e}")


def is_langfuse_enabled() -> bool:
    """Check if Langfuse is enabled via environment variables."""
    if not LANGFUSE_AVAILABLE:
        return False

    # Check if required env vars are set
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")

    return bool(secret_key and public_key)


def get_langfuse_client() -> Optional[Any]:
    """Get direct Langfuse client for API calls."""
    if not is_langfuse_enabled() or Langfuse is None:
        return None

    try:
        # Fix SSL certificate issue on Windows by disabling verification
        import httpx
        import warnings

        # Suppress SSL warnings when verification is disabled
        warnings.filterwarnings('ignore', message='Unverified HTTPS request')

        # Create HTTP client with SSL verification disabled for Windows compatibility
        http_client = httpx.Client(verify=False, timeout=10.0)

        client = Langfuse(
            secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
            public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
            host=os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com"),
            httpx_client=http_client,
            # Set SDK to silent mode to prevent console spam
            enabled=True,
            debug=False,
        )
        return client
    except Exception as e:
        log.debug(f"Langfuse client creation failed (will continue without tracing): {e}")
        return None


def get_langfuse_handler(
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    tags: Optional[list] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Any]:
    """
    Get Langfuse callback handler for LangChain/LangGraph.

    Args:
        session_id: Optional session ID for grouping traces
        user_id: Optional user ID for tracking
        tags: Optional list of tags for categorization
        metadata: Optional metadata dictionary

    Returns:
        CallbackHandler instance or None if Langfuse is not enabled
    """
    if not is_langfuse_enabled() or CallbackHandler is None:
        return None

    try:
        handler = CallbackHandler(
            session_id=session_id,
            user_id=user_id,
            tags=tags or [],
            metadata=metadata or {},
        )
        return handler
    except Exception as e:
        log.error(f"Failed to create Langfuse handler: {e}")
        return None


def observe_agent(agent_name: str, **observe_kwargs):
    """
    Decorator to observe agent execution with Langfuse.

    Usage:
        @observe_agent("generator", metadata={"version": "1.0"})
        async def process_generator(state):
            ...

    Args:
        agent_name: Name of the agent for tracking
        **observe_kwargs: Additional kwargs passed to @observe decorator
    """
    def decorator(func):
        if not is_langfuse_enabled() or observe is None:
            # If Langfuse is not enabled, return function unchanged
            return func

        # Apply Langfuse @observe decorator
        import inspect

        if inspect.iscoroutinefunction(func):
            @observe(name=agent_name, **observe_kwargs)
            @wraps(func)
            async def async_wrapper(*args, **kwargs):
                try:
                    # Add agent context to Langfuse
                    if langfuse_context:
                        langfuse_context.update_current_trace(
                            name=agent_name,
                            tags=[agent_name, "agent"],
                        )
                    result = await func(*args, **kwargs)

                    # Log success
                    if langfuse_context:
                        langfuse_context.update_current_observation(
                            output={"status": "success", "agent": agent_name}
                        )

                    return result
                except Exception as e:
                    # Log error to Langfuse
                    if langfuse_context:
                        langfuse_context.update_current_observation(
                            level="ERROR",
                            output={"status": "error", "error": str(e), "agent": agent_name}
                        )
                    raise
            return async_wrapper
        else:
            @observe(name=agent_name, **observe_kwargs)
            @wraps(func)
            def sync_wrapper(*args, **kwargs):
                try:
                    # Add agent context to Langfuse
                    if langfuse_context:
                        langfuse_context.update_current_trace(
                            name=agent_name,
                            tags=[agent_name, "agent"],
                        )
                    result = func(*args, **kwargs)

                    # Log success
                    if langfuse_context:
                        langfuse_context.update_current_observation(
                            output={"status": "success", "agent": agent_name}
                        )

                    return result
                except Exception as e:
                    # Log error to Langfuse
                    if langfuse_context:
                        langfuse_context.update_current_observation(
                            level="ERROR",
                            output={"status": "error", "error": str(e), "agent": agent_name}
                        )
                    raise
            return sync_wrapper

    return decorator


def trace_llm_call(
    llm_instance: Any,
    messages: list,
    session_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    trace_name: Optional[str] = None,
) -> Any:
    """
    Helper to trace LLM calls with Langfuse using direct client integration.

    Usage:
        from utils.langfuse_config import trace_llm_call

        llm = _get_llm()
        response = await trace_llm_call(
            llm,
            [system_message, human_message],
            session_id=state.get("session_id"),
            metadata={"agent": "generator"},
            trace_name="generator_llm_call"
        )

    Args:
        llm_instance: LangChain LLM instance
        messages: List of messages to send
        session_id: Optional session ID
        metadata: Optional metadata
        trace_name: Name for the trace

    Returns:
        LLM response
    """
    import inspect

    # Get Langfuse client
    langfuse_client = get_langfuse_client()

    if langfuse_client and trace_name:
        # Create a trace
        trace = langfuse_client.trace(
            name=trace_name,
            session_id=session_id,
            metadata=metadata or {}
        )

        try:
            # Create a generation span
            generation = trace.generation(
                name=trace_name,
                input=messages,
                metadata=metadata or {}
            )

            # Call LLM
            if inspect.iscoroutinefunction(getattr(llm_instance, 'ainvoke', None)):
                import asyncio
                response = asyncio.create_task(llm_instance.ainvoke(messages))
                result = asyncio.run(response) if not asyncio.get_event_loop().is_running() else response
            else:
                result = llm_instance.invoke(messages)

            # Update generation with output
            generation.end(output=str(result))

            return result
        except Exception as e:
            if generation:
                generation.end(output={"error": str(e)}, level="ERROR")
            raise
    else:
        # Fallback without Langfuse
        if inspect.iscoroutinefunction(getattr(llm_instance, 'ainvoke', None)):
            return llm_instance.ainvoke(messages)
        else:
            return llm_instance.invoke(messages)


def get_langfuse_config(
    session_id: Optional[str] = None,
    tags: Optional[list] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Get LangChain config dict with Langfuse callback.

    Usage:
        config = get_langfuse_config(session_id="123", tags=["production"])
        response = await llm.ainvoke(messages, config=config)

    Args:
        session_id: Optional session ID
        tags: Optional tags
        metadata: Optional metadata

    Returns:
        Config dictionary for LangChain
    """
    handler = get_langfuse_handler(session_id=session_id, tags=tags, metadata=metadata)

    if handler:
        return {"callbacks": [handler]}
    else:
        return {}


def log_llm_call(
    agent_name: str,
    input_messages: Any,
    output_response: Any,
    session_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
):
    """
    Manually log an LLM call to Langfuse (use when CallbackHandler doesn't work).

    Usage:
        response = await llm.ainvoke(messages)
        log_llm_call("generator", messages, response, session_id="123")
    """
    client = get_langfuse_client()
    if not client:
        return

    try:
        # Extract content from messages
        if isinstance(input_messages, list):
            input_str = "\n".join([str(m.content) if hasattr(m, 'content') else str(m) for m in input_messages])
        else:
            input_str = str(input_messages)

        # Extract output
        output_str = output_response.content if hasattr(output_response, 'content') else str(output_response)

        # Create trace
        client.trace(
            name=f"{agent_name}_llm_call",
            session_id=session_id,
            metadata=metadata or {},
            input=input_str[:2000],  # Limit size
            output=str(output_str)[:2000],  # Limit size
        )

        # Flush to ensure trace is sent (non-blocking)
        try:
            client.flush()
        except Exception:
            pass  # Flush errors are non-critical

        log.debug(f"✓ Logged LLM call to Langfuse: {agent_name}")
    except Exception as e:
        # Silently catch all Langfuse errors to prevent disrupting workflow
        log.debug(f"Langfuse logging skipped for {agent_name}: {e}")


# Log Langfuse status on module import
if is_langfuse_enabled():
    log.info("✓ Langfuse integration enabled - Tracing active")
else:
    if LANGFUSE_AVAILABLE:
        log.warning("⚠ Langfuse installed but not configured - Check environment variables")
    else:
        log.warning("⚠ Langfuse not available - Install with: pip install langfuse")

