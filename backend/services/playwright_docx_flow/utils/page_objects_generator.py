"""
Page Objects generator for Playwright tests.
Creates a standard page-objects folder structure with base page and example pages.
"""

from pathlib import Path
from typing import Dict
from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("PageObjectsGenerator")


def generate_page_objects_folder(output_dir: str, base_url: str = "") -> Dict[str, str]:
    """
    Generate a page-objects folder with base page and example page classes.
    
    Args:
        output_dir: The output directory where page-objects folder will be created
        base_url: The base URL for the application
        
    Returns:
        Dict with paths to created files
    """
    page_objects_dir = Path(output_dir) / "page-objects"
    page_objects_dir.mkdir(parents=True, exist_ok=True)
    
    created_files = {}
    
    # Create BasePage.ts
    base_page_content = '''import { Page, Locator } from '@playwright/test';

/**
 * Base Page class that all page objects should extend.
 * Provides common functionality and utilities for all pages.
 */
export class BasePage {
  readonly page: Page;
  readonly baseURL: string;

  constructor(page: Page, baseURL: string = '') {
    this.page = page;
    this.baseURL = baseURL;
    this.page.setDefaultNavigationTimeout(60 * 1000);
    this.page.setDefaultTimeout(60 * 1000);
  }

  /**
   * Navigate to a specific path relative to baseURL
   * @param path - The path to navigate to (e.g., '/login', '/products/123')
   */
  async goto(path: string = '/') {
    const url = this.baseURL ? `${this.baseURL}${path}` : path;
    await this.page.goto(url);
    await this.page.waitForLoadState('networkidle');
  }

  /**
   * Wait for an element to be visible
   * @param locator - The locator to wait for
   * @param timeout - Optional timeout in milliseconds
   */
  async waitForVisible(locator: Locator, timeout?: number) {
    await locator.waitFor({ state: 'visible', timeout });
  }

  /**
   * Wait for an element to be hidden
   * @param locator - The locator to wait for
   * @param timeout - Optional timeout in milliseconds
   */
  async waitForHidden(locator: Locator, timeout?: number) {
    await locator.waitFor({ state: 'hidden', timeout });
  }

  /**
   * Click an element with wait
   * @param locator - The locator to click
   */
  async clickElement(locator: Locator) {
    await locator.waitFor({ state: 'visible' });
    await locator.click();
  }

  /**
   * Fill a text input with wait
   * @param locator - The input locator
   * @param text - The text to fill
   */
  async fillInput(locator: Locator, text: string) {
    await locator.waitFor({ state: 'visible' });
    await locator.fill(text);
  }

  /**
   * Get text content of an element
   * @param locator - The locator to get text from
   * @returns The text content
   */
  async getText(locator: Locator): Promise<string> {
    await locator.waitFor({ state: 'visible' });
    return await locator.textContent() || '';
  }

  /**
   * Check if an element is visible
   * @param locator - The locator to check
   * @returns True if visible, false otherwise
   */
  async isVisible(locator: Locator): Promise<boolean> {
    try {
      await locator.waitFor({ state: 'visible', timeout: 5000 });
      return true;
    } catch {
      return false;
    }
  }
}
'''
    
    base_page_path = page_objects_dir / "BasePage.ts"
    with open(base_page_path, "w", encoding="utf-8") as f:
        f.write(base_page_content)
    created_files["BasePage"] = str(base_page_path)
    log.info(f"Created BasePage: {base_page_path}")
    
    # Create HomePage.ts as an example
    home_page_content = '''import { Page, Locator } from '@playwright/test';
import { BasePage } from './BasePage';

/**
 * Home Page object representing the main landing page.
 * Extend this class and add your specific locators and methods.
 */
export class HomePage extends BasePage {
  // Define your page-specific locators here
  readonly header: Locator;
  readonly navigation: Locator;
  readonly searchInput: Locator;
  readonly searchButton: Locator;

  constructor(page: Page, baseURL: string = '') {
    super(page, baseURL);
    
    // Initialize locators - Update these based on your application
    this.header = page.locator('header');
    this.navigation = page.locator('nav');
    this.searchInput = page.getByRole('searchbox').first().or(
      page.locator('input[type="search"], input[placeholder*="search" i]').first()
    );
    this.searchButton = page.locator('button[type="submit"]').first();
  }

  async open() {
    await this.goto('/');
    try {
      await this.page.getByRole('searchbox').first().waitFor({ state: 'visible', timeout: 15000 });
    } catch {
      await this.searchInput.waitFor({ state: 'visible', timeout: 15000 });
    }
  }

  /**
   * Perform a search
   * @param query - The search query
   */
  async search(query: string) {
    await this.fillInput(this.searchInput, query);
    await this.clickElement(this.searchButton);
  }

  /**
   * Check if navigation is visible
   * @returns True if navigation is visible
   */
  async isNavigationVisible(): Promise<boolean> {
    return await this.isVisible(this.navigation);
  }
}
'''
    
    home_page_path = page_objects_dir / "HomePage.ts"
    with open(home_page_path, "w", encoding="utf-8") as f:
        f.write(home_page_content)
    created_files["HomePage"] = str(home_page_path)
    log.info(f"Created HomePage: {home_page_path}")
    
    # Create README.md with instructions
    readme_content = f'''# Page Objects

This folder contains Page Object Model (POM) classes for the Playwright tests.

## Structure

- **BasePage.ts**: Base class that all page objects extend. Provides common utilities.
- **HomePage.ts**: Example page object for the home page.

## Usage

### Creating a New Page Object

1. Create a new file in this directory (e.g., `LoginPage.ts`)
2. Import and extend `BasePage`
3. Define your locators in the constructor
4. Add page-specific methods

Example:

```typescript
import {{ Page, Locator }} from '@playwright/test';
import {{ BasePage }} from './BasePage';

export class LoginPage extends BasePage {{
  readonly usernameInput: Locator;
  readonly passwordInput: Locator;
  readonly loginButton: Locator;

  constructor(page: Page, baseURL: string = '{base_url}') {{
    super(page, baseURL);
    
    this.usernameInput = page.locator('#username');
    this.passwordInput = page.locator('#password');
    this.loginButton = page.locator('button[type="submit"]');
  }}

  async login(username: string, password: string) {{
    await this.goto('/login');
    await this.fillInput(this.usernameInput, username);
    await this.fillInput(this.passwordInput, password);
    await this.clickElement(this.loginButton);
  }}
}}
```

### Using Page Objects in Tests

```typescript
import {{ test, expect }} from '@playwright/test';
import {{ HomePage }} from '../page-objects/HomePage';
import {{ LoginPage }} from '../page-objects/LoginPage';

test('user can login', async ({{ page }}) => {{
  const homePage = new HomePage(page);
  const loginPage = new LoginPage(page);
  
  await homePage.open();
  await loginPage.login('user@example.com', 'password123');
  
  await expect(page).toHaveURL(/dashboard/);
}});
```

## Benefits of Page Object Model

1. **Maintainability**: Changes to UI only require updates in one place
2. **Reusability**: Page methods can be reused across multiple tests
3. **Readability**: Tests are more readable and business-focused
4. **Separation of Concerns**: Test logic separated from page interactions

## Best Practices

1. Keep page objects focused on a single page or component
2. Don't include test assertions in page objects (only actions)
3. Use descriptive method names (e.g., `loginWithCredentials()` not `doLogin()`)
4. Return page objects to allow method chaining when appropriate
5. Use `waitFor` methods from BasePage for reliable interactions
'''
    
    readme_path = page_objects_dir / "README.md"
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)
    created_files["README"] = str(readme_path)
    log.info(f"Created README: {readme_path}")
    
    return created_files


