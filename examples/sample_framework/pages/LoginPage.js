const { loginPageLocators } = require('../pageObjects/LoginPage');

class LoginPage {
  constructor(page) {
    this.page = page;
  }

  _resolveDefinition(definition) {
    if (!definition) return this.page.locator('body');
    if (typeof definition === 'string') return this.page.locator(definition);
    if (definition.kind === 'role') return this.page.getByRole(definition.role, definition.options || {});
    if (definition.kind === 'label') return this.page.getByLabel(definition.value);
    if (definition.kind === 'placeholder') return this.page.getByPlaceholder(definition.value);
    if (definition.kind === 'text') return this.page.getByText(definition.value, definition.options || {});
    if (definition.kind === 'testid') return this.page.locator(definition.fallback || `[data-testid="${definition.value}"]`);
    return this.page.locator(definition.fallback || definition.value || 'body');
  }

  _resolveByKey(key) {
    return this._resolveDefinition(loginPageLocators[key]);
  }

  async open(url) {
    // navigate to URL as "https://www.saucedemo.com"
    
  }

  async enterUserName(value) {
    // enter the username value in username input box
  }

  async enterPassword(value) {
     // enter the password value in username input box
  }

  async clickLoginButton() {
    // click login button
  }
}

module.exports = { LoginPage };
