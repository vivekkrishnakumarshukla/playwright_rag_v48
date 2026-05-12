class CheckOutPage {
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

    async verifyCheckoutYourInfoLabel(){
        // verify "Checkout: Your Information" label on the page
    }

    async enterFirstName(value){
        // enter "First Name" in input box
    }

     async enterLastName(value){
        // enter "Last Name" in input box
    }

     async enterZipPostalCode(value){
        // enter "Zip/Postal Code" in input box
    }

    async clickContinueButton(){

        // click "Continue" button
    }

    async verifyCheckoutOverviewLbl(expectedText){

        // verify "Checkout: Overview" Text
    }

    async verifyPayInfoLabel(expectedText){

        // verify "Payment Information:" Text
    }

    async clickFinishButton(){
        // click "Finish" button
    }

    async verifyCheckoutCompleteLabel(expectedText){

        //verify "Checkout: Complete!" label
    }

    async clickBackToHone(){

        // click "BackHome" button
    }
}

module.exports = { CheckOutPage };
