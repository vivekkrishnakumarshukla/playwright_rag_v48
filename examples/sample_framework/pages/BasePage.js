const { expect } = require('@playwright/test');

class BasePage {
  constructor(page) {
    this.page = page;
  }

  _resolve(selector) { return this.page.locator(selector); }
  async type(selector, value) { await this._resolve(selector).fill(value); }
  async click(selector) { await this._resolve(selector).click(); }
  async verifyPageLabel(selector, expectedText) { const locator = this._resolve(selector); if (expectedText) await expect(locator).toContainText(expectedText); else await expect(locator).toBeVisible(); }
  async datePicker(selector, value) { await this._resolve(selector).fill(value); }
  async dropDown(selector, value) { await this._resolve(selector).selectOption(value); }
}

module.exports = { BasePage };
