const { expect } = require('@playwright/test');
const { dashboardPageLocators } = require('../pageObjects/DashboardPage');

class DashboardPage {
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
    return this._resolveDefinition(dashboardPageLocators[key]);
  }

  async verifyInventoryVisible() {
    await expect(this._resolveByKey('inventoryList')).toBeVisible();
  }

  async openMenu() {
    await this._resolveByKey('burgerMenuButton').click();
  }

  async verifyDashboardPageTitle(){
    // verify page title
  }

  async verifyProductsLabel(){
    // verify the "Products" label on the page - left top
  }

  async verifyContextMenuAvailability(){
    // verify context menu available on page [note- at top left corner of screen]
  }

  async clickContextMenu(){
    // click context menu   
  }

  async verifyAllItemsList(expectedText){
    // verify "All Items" available
  }
  async verifyAboutList(expectedText){
    // Verify "About" available
  }
  async verifyLogoutList(expectedText){
    // Verify "Logout" available
  }
  async verifyResetAppStateList(expectedText){
    // Verify "Reset App State" available
  }

  async clickAddToCartButton(){
    // click "Add To Cart" button of first product
  }

  async clickCartIcon(){
    // click "Cart" icon [note - at top-right corner of the screen/page]
  }

  async verifyYourCartLabel(){
    // Verify the "Your Cart" Text
  }

  async clickCheckoutButton(){
    // click checkout button
  }
}

module.exports = { DashboardPage };
