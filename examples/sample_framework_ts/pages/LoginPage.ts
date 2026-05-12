import { expect, type Locator, type Page } from '@playwright/test';
import { loginPageLocators } from '../pageObjects/LoginPage';
import { BasePage } from './BasePage';

export export class LoginPage {
  private page: Page;
  private base: BasePage;
  constructor(page: Page) {
    this.page = page;
    this.base = new BasePage(page);
  }
  private _escapeRegex(value: string): string {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  private _matcher(value: any, exact?: boolean): any {
    if (value instanceof RegExp) return value;
    if (typeof value !== 'string') return value;
    return exact ? value : new RegExp(this._escapeRegex(value), 'i');
  }

  private _withFallback(primary: Locator, definition: any): Locator {
    if (definition?.fallback && typeof definition.fallback === 'string') {
      return primary.or(this.page.locator(definition.fallback)).first();
    }
    return primary.first();
  }

  private _resolveDefinition(definition: any): Locator {
    if (!definition) return this.page.locator('body');
    if (typeof definition === 'string') return this.page.locator(definition).first();
    if (definition.kind === 'selector') return this.page.locator(definition.value || definition.fallback || 'body').first();
    if (definition.kind === 'role') {
      const options: any = { ...(definition.options || {}) };
      if (definition.name) options.name = this._matcher(definition.name, definition.exact);
      return this._withFallback(this.page.getByRole(definition.role, options), definition);
    }
    if (definition.kind === 'label') return this._withFallback(this.page.getByLabel(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'placeholder') return this._withFallback(this.page.getByPlaceholder(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'text') return this._withFallback(this.page.getByText(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'testid') return this.page.locator(definition.fallback || `[data-testid="${definition.value}"], [data-test="${definition.value}"], [data-qa="${definition.value}"]`).first();
    if (typeof definition?.value === 'string') return this.page.locator(definition.value).first();
    if (typeof definition?.fallback === 'string') return this.page.locator(definition.fallback).first();
    return this.page.locator('body');
  }
  protected _resolveByKey(key: string): Locator {
    return this._resolveDefinition((loginPageLocators as Record<string, any>)[key]);
  }

  async open(url: string): Promise<void> {
    await this.page.goto(url);
    await expect(this.page).toHaveTitle(/Swag Labs/i);
  }

  async enterUsername(value: string): Promise<void> {
    await this._resolveByKey('usernameInput').fill(value);
  }

  async enterPassword(value: string): Promise<void> {
    await this._resolveByKey('passwordInput').fill(value);
  }

  async clickLoginButton(): Promise<void> {
    await this._resolveByKey('loginButton').click();
  }
  protected _selectorByKey(key: string): string {
    const definition = (loginPageLocators as Record<string, any>)[key];
    if (typeof definition === 'string') return definition;
    if (typeof definition?.value === 'string') return definition.value;
    if (typeof definition?.fallback === 'string') return definition.fallback;
    return 'body';
  }
}
