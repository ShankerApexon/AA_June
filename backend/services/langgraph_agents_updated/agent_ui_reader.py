from typing import Dict, Any, List
from services.web_scraper.playwright_scraper import PlaywrightScraper
from logger import putlog
import json
import os
import asyncio
import sys

log = putlog("AgentUIReader")

def _run_scraper_async_thread(url):
    """
    Runs the async scraper in a separate thread.
    On Windows, it ensures the correct EventLoopPolicy is used.
    """
    
    # Inner async logic
    async def _async_logic():
        scraper = PlaywrightScraper(url)
        try:
            return await scraper.extract_all()
        finally:
            await scraper.close()

    # Set up loop policy for Windows if needed
    if sys.platform == "win32":
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        except Exception as e:
            log.warning(f"Could not set WindowsProactorEventLoopPolicy: {e}")

    # Create and run a fresh loop for this thread
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(_async_logic())
    finally:
        loop.close()


async def process_ui_reader(state: Dict[str, Any]) -> Dict[str, Any]:
    log.info("UI Reader: Starting to scan application URL using PlaywrightScraper (Threaded)")
    application_url = state.get("application_url")
    
    if not application_url:
        log.warning("UI Reader: No application URL provided. Skipping UI scan.")
        updated_state = state.copy()
        updated_state.update({
            "locator_map": {},
            "page_snapshot": "",
            "current_agent": "ui_reader",
            "status": "ui_reader_skipped"
        })
        return updated_state

    locator_map = {}
    page_snapshot = ""

    try:
        # Run the scraper in a separate thread to handle event loop issues on Windows
        log.info("UI Reader: Offloading scraping to separate thread...")
        scrape_data = await asyncio.to_thread(_run_scraper_async_thread, application_url)
        
        # Transform Output
        locators_list = scrape_data.get("locators", [])
        
        # Build Locator Map (Name -> Selector)
        for loc in locators_list:
            # Determine best name/key
            name_candidates = [
                loc.get("data-testid"),
                loc.get("name"),
                loc.get("id"),
                loc.get("data-id"),
                loc.get("text"),
                loc.get("href") # Fallback for links
            ]
            
            # Find first non-empty candidate
            name = next((n for n in name_candidates if n and str(n).strip()), None)
            
            # Determine best selector
            # Preference: data-testid > id > name > css class > xpath
            selector = loc.get("testid_selector") or \
                      loc.get("css_selector") or \
                      loc.get("name_selector") or \
                      loc.get("xpath") or \
                      loc.get("text_xpath")
            
            if name and selector:
                # Sanitize key
                key = str(name).lower()[:50] # Limit length
                key = "".join(c if c.isalnum() else "_" for c in key)
                key = key.strip("_")
                
                if key and selector:
                    locator_map[key] = selector

        # Create Snapshot (Generic JSON representation)
        page_snapshot = json.dumps(locators_list, indent=2)
        
        log.info(f"UI Reader: Extracted {len(locator_map)} mapped locators.")

        # print("locator_map: ", locator_map)
        # os.makedirs("../to_delete", exist_ok=True)
        # with open("../to_delete/debug.txt", "w", encoding="utf-8") as f:
        #     f.write(f"--- UI Reader Output ({application_url}) ---\n")
        #     f.write(f"Locator Map: {json.dumps(locator_map, indent=2)}\n")
        #     f.write(f"Page Snapshot (First 500 chars): {page_snapshot[:500]}...\n")
        #     f.write(f"len(locator_map): {len(locator_map)}\nlen(page_snapshot): {len(page_snapshot)}\n")
        #     f.write("\n\n")

        updated_state = state.copy()
        updated_state.update({
            "locator_map": locator_map,
            "page_snapshot": page_snapshot,
            "current_agent": "ui_reader",
            "status": "ui_reader_completed"
        })
        return updated_state

    except Exception as e:
        log.error(f"UI Reader critical error: {e}", exc_info=True)
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed"})
        return updated_state
