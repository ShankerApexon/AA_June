import asyncio
from langchain_community.agent_toolkits import PlayWrightBrowserToolkit
from langchain_community.tools.playwright.utils import create_async_playwright_browser
from langchain_core.tools import StructuredTool

# An asynchronous function to load the tools
async def load_playwright_tools():
    # Create an async browser instance
    async_browser = create_async_playwright_browser()
    # Instantiate the toolkit from the browser instance
    toolkit = PlayWrightBrowserToolkit.from_browser(async_browser=async_browser)
    # Get the list of tools
    tools = toolkit.get_tools()
    return tools

# Synchronous wrapper to call the async function (if needed for synchronous parts of your app)
def load_playwright_tools_sync():
    return asyncio.run(load_playwright_tools())

# Get the tools
# Note: You need an active asyncio event loop to run this in a script or a Jupyter notebook
# If using a notebook, run: nest_asyncio.apply() first
tools = load_playwright_tools_sync()