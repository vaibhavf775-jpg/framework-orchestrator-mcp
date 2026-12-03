import type { Locator, Page } from '@playwright/test';

/** Shared helpers for every page object. Locators auto-wait; never add fixed sleeps. */
export abstract class BasePage {
  protected readonly page: Page;

  protected constructor(page: Page) {
    this.page = page;
  }

  /** Navigate to a path relative to `baseURL`. */
  async goto(path = '/'): Promise<void> {
    await this.page.goto(path);
  }

  /** Current document title. */
  async title(): Promise<string> {
    return this.page.title();
  }

  protected async click(locator: Locator): Promise<void> {
    await locator.click();
  }

  protected async fill(locator: Locator, value: string): Promise<void> {
    await locator.fill(value);
  }

  protected async textOf(locator: Locator): Promise<string> {
    return (await locator.innerText()).trim();
  }

  protected async isVisible(locator: Locator): Promise<boolean> {
    return locator.isVisible();
  }
}
