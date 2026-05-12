const { expect } = require('@playwright/test');
const { loginPageLocators } = require('../pageObjects/LoginPage');
const { BasePage } = require('./BasePage');

class LoginPage {
  constructor(page) {
    this.page = page;
    this.base = new BasePage(page);
  }
  _escapeRegex(value) {
    return String(value).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  _matcher(value, exact) {
    if (value instanceof RegExp) return value;
    if (typeof value !== 'string') return value;
    return exact ? value : new RegExp(this._escapeRegex(value), 'i');
  }

  _withFallback(primary, definition) {
    if (definition && definition.fallback && typeof definition.fallback === 'string') {
      return primary.or(this.page.locator(definition.fallback)).first();
    }
    return primary.first();
  }

  _resolveDefinition(definition) {
    if (!definition) return this.page.locator('body');
    if (typeof definition === 'string') return this.page.locator(definition).first();
    if (definition.kind === 'selector') return this.page.locator(definition.value || definition.fallback || 'body').first();
    if (definition.kind === 'role') {
      const options = { ...(definition.options || {}) };
      if (definition.name) options.name = this._matcher(definition.name, definition.exact);
      return this._withFallback(this.page.getByRole(definition.role, options), definition);
    }
    if (definition.kind === 'label') return this._withFallback(this.page.getByLabel(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'placeholder') return this._withFallback(this.page.getByPlaceholder(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'text') return this._withFallback(this.page.getByText(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'testid') return this.page.locator(definition.fallback || `[data-testid="${definition.value}"], [data-test="${definition.value}"], [data-qa="${definition.value}"]`).first();
    if (definition && typeof definition.value === 'string') return this.page.locator(definition.value).first();
    if (definition && typeof definition.fallback === 'string') return this.page.locator(definition.fallback).first();
    return this.page.locator('body');
  }
  _resolveByKey(key) {
    return this._resolveDefinition(loginPageLocators[key]);
  }

  async open(url) {
    await this.page.goto(url);
    await expect(this.page).toHaveTitle(/Swag Labs/i);
  }

  async enterUsername(value) {
    await this._resolveByKey('usernameInput').fill(value);
  }

  async enterPassword(value) {
    await this._resolveByKey('passwordInput').fill(value);
  }

  async clickLoginButton() {
    await this._resolveByKey('loginButton').click();
  }
  _selectorByKey(key) {
    const definition = loginPageLocators[key];
    if (typeof definition === 'string') return definition;
    if (definition && typeof definition.value === 'string') return definition.value;
    if (definition && typeof definition.fallback === 'string') return definition.fallback;
    return 'body';
  }
}

module.exports = LoginPage;
module.exports.LoginPage = LoginPage;
