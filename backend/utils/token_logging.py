from langchain_core.callbacks import AsyncCallbackHandler
from logger import putlog

log = putlog(__file__)


class TokenLoggingCallbackHandler(AsyncCallbackHandler):
    """Logs LLM token usage after every LLM call via the shared application logger."""

    def __init__(self, agent_name: str = ""):
        super().__init__()
        self.agent_name = agent_name

    async def on_llm_end(self, response, **kwargs):
        try:
            usage = None
            model_name = "unknown"
            if response.llm_output:
                usage = response.llm_output.get("token_usage") or response.llm_output.get("usage")
                model_name = response.llm_output.get("model_name", "unknown")

            if usage:
                input_tokens = usage.get("prompt_tokens", 0)
                output_tokens = usage.get("completion_tokens", 0)
                total_tokens = usage.get("total_tokens", input_tokens + output_tokens)

                agent_label = self.agent_name if self.agent_name else "LLM"

                log.info(
                    f"{agent_label} | Model: {model_name} | "
                    f"Input (prompt): {input_tokens:,} tokens | "
                    f"Output (response): {output_tokens:,} tokens | "
                    f"Total: {total_tokens:,} tokens"
                )
        except Exception:
            pass
