# FieldRules.ps1 - what to look for on the Vyapar New Sale Invoice form.
# Every rule is derived from the VyaparExplorer run run-20261124-182858 (Vyapar 37.1.0).
# Evidence column: the explorer stages in which the control was observed.
#
# Find.Type values:
#   Id              exact AutomationId (case-sensitive) + allowed control types
#   Name            accessible Name regex + allowed control types
#   ClassToken      class-name token regex + allowed control types
#   LabelRight      nearest control on the same row, right of a Text label matching LabelRegex
#   LabelContainer  control inside the same container (up to MaxUp ancestors) as a Text label
#   NamedGroupChild control inside a Group whose Name matches GroupNameRegex
#
# Flags:
#   Required     must be present whenever the sale form is visible
#   Conditional  only exists in some form states (missing => NOT-PRESENT, not an error)
#   MenuOnly     only exists while the "Save or share" menu is open (missing => UNVERIFIED)
#   Danger       action control: reported for safety allow/deny lists, never operated

$script:FieldSpecs = @(
    # ---------------- Header ----------------
    @{ Key = 'formTab'; Label = 'Transaction tab (form type)'; Category = 'Header'; Required = $false
        Find = @{ Type = 'Name'; NameRegex = '^(Sale|Purchase|Estimate|Proforma|Sale Order|Delivery Challan|Payment-In)[A-Za-z /]* #\d+$'; ControlTypes = @('Text') }
        AllowNameRegex = '^[A-Za-z /-]+ #\d+$'; ExpectedPatterns = @(); Evidence = '04,06,07,08' }

    @{ Key = 'firmSelector'; Label = 'Company / business firm selector'; Category = 'Header'; Required = $false
        Conditional = 'observed in stages 06-08 but not in 04; may depend on load timing or number of firms'
        Find = @{ Type = 'Name'; NameRegex = '^Select business firm$'; ControlTypes = @('Button') }
        ExpectedPatterns = @('Invoke'); DisplayText = 'DescendantText'; Evidence = '06,07,08' }

    @{ Key = 'firmDropdown'; Label = 'Firm selection dropdown button'; Category = 'Header'; Required = $false
        Conditional = 'appears together with firmSelector'
        Find = @{ Type = 'Name'; NameRegex = '^Open firm selection dropdown$'; ControlTypes = @('Button') }
        ExpectedPatterns = @('ExpandCollapse'); Evidence = '06,07,08' }

    @{ Key = 'creditCashSwitch'; Label = 'Credit / Cash switch (mapping unverified)'; Category = 'Header'; Required = $false
        Find = @{ Type = 'ClassToken'; ClassRegex = '\sMuiSwitch-input'; ControlTypes = @('CheckBox') }
        ExpectedPatterns = @('Toggle'); Evidence = '04,06,07,08'
        Note = 'Unlabelled switch; texts "Credit" and "Cash" sit beside it. Which state means which is NOT verified.' }

    # ---------------- Customer ----------------
    @{ Key = 'partyField'; Label = 'Customer / party search field'; Category = 'Customer'; Required = $true
        Find = @{ Type = 'Id'; Id = 'salePurchasePartyDropdown'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '04,06,07,08'
        Note = 'react-autosuggest input. Suggestion list is a separate List (react-autowhatever-1) that only exists while typing/open.' }

    @{ Key = 'partyPhone'; Label = 'Customer phone number'; Category = 'Customer'; Required = $false
        Find = @{ Type = 'NamedGroupChild'; GroupNameRegex = '^Customer phone number input$'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '04,06,07,08' }

    # ---------------- Invoice details ----------------
    @{ Key = 'invoiceNumber'; Label = 'Invoice number'; Category = 'Invoice'; Required = $true
        Find = @{ Type = 'LabelRight'; LabelRegex = '^Invoice Number$'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '04,06,07,08' }

    @{ Key = 'invoiceDate'; Label = 'Invoice date'; Category = 'Invoice'; Required = $true
        Find = @{ Type = 'LabelRight'; LabelRegex = '^Invoice Date$'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value', 'ExpandCollapse'); Evidence = '04,06,07,08' }

    @{ Key = 'stateOfSupply'; Label = 'State of supply'; Category = 'Invoice'; Required = $false
        Find = @{ Type = 'Id'; Id = 'search-box-placeOfSupply'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '04,06,07,08' }

    # ---------------- Line items (table-level; per-row columns are in RowColumns) ----------------
    @{ Key = 'lineItemTable'; Label = 'Line item table'; Category = 'Lines'; Required = $true
        Find = @{ Type = 'ClassToken'; ClassRegex = '\slineItemTableContainer(\s|$)'; ControlTypes = @('Table', 'DataGrid') }
        ExpectedPatterns = @('Grid', 'Table'); Evidence = '04,06,07,08' }

    @{ Key = 'addRow'; Label = 'Add a new invoice item (row)'; Category = 'Lines'; Required = $false; Danger = $true
        Find = @{ Type = 'Id'; Id = 'btn-sale-form-add-row'; ControlTypes = @('Button') }
        ExpectedName = '^Add a new invoice item$'; ExpectedPatterns = @('Invoke'); Evidence = '04,06,07,08' }

    @{ Key = 'priceTaxToggle'; Label = 'Price with/without tax toggle'; Category = 'Lines'; Required = $false; Danger = $true
        Find = @{ Type = 'Name'; NameRegex = '^Toggle between price with tax'; ControlTypes = @('Button') }
        ExpectedPatterns = @('Invoke'); Evidence = '04,06,07,08' }

    # ---------------- Totals ----------------
    @{ Key = 'roundOffToggle'; Label = 'Round-off enable checkbox'; Category = 'Totals'; Required = $false
        Find = @{ Type = 'Name'; NameRegex = '^Enable or disable round off'; ControlTypes = @('CheckBox') }
        ExpectedPatterns = @('Toggle'); Evidence = '04,06,07,08' }

    @{ Key = 'roundOffAmount'; Label = 'Round-off amount'; Category = 'Totals'; Required = $false
        Find = @{ Type = 'Name'; NameRegex = '^Round off amount$'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '04,06,07,08' }

    @{ Key = 'total'; Label = 'Total transaction amount'; Category = 'Totals'; Required = $true
        Find = @{ Type = 'Name'; NameRegex = '^Total transaction amount$'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '04,06,07,08'
        Note = 'Editable while there are no items; read-only and disabled once items exist (stage 08).' }

    # ---------------- Payment (only after items exist) ----------------
    @{ Key = 'paymentType'; Label = 'Payment type selector'; Category = 'Payment'; Required = $false
        Conditional = 'appears only after at least one item line exists'
        Find = @{ Type = 'LabelContainer'; LabelRegex = '^Payment Type$'; ControlTypes = @('Button', 'ComboBox'); MaxUp = 4 }
        ExpectedPatterns = @('ExpandCollapse'); DisplayText = 'Name'; Evidence = '08'
        Note = 'Button Name is the CURRENT payment type (e.g. Cash), so it cannot be located by Name.' }

    @{ Key = 'received'; Label = 'Received amount'; Category = 'Payment'; Required = $false
        Conditional = 'appears only after at least one item line exists'
        Find = @{ Type = 'Name'; NameRegex = '^Received amount$'; ControlTypes = @('Edit') }
        ExpectedPatterns = @('Value'); Evidence = '08' }

    @{ Key = 'fullyPaid'; Label = 'Mark transaction as fully paid'; Category = 'Payment'; Required = $false
        Conditional = 'appears only after at least one item line exists'
        Find = @{ Type = 'Name'; NameRegex = '^Mark transaction as fully paid$'; ControlTypes = @('CheckBox') }
        ExpectedPatterns = @('Toggle'); Evidence = '08' }

    @{ Key = 'balance'; Label = 'Balance amount (display)'; Category = 'Payment'; Required = $false
        Conditional = 'appears only after at least one item line exists'
        Find = @{ Type = 'Name'; NameRegex = '^Balance amount$'; ControlTypes = @('StatusBar', 'Text', 'Group') }
        ExpectedPatterns = @(); DisplayText = 'DescendantText'; Evidence = '08' }

    # ---------------- Actions (never operated by this tool) ----------------
    @{ Key = 'save'; Label = 'Save transaction'; Category = 'Actions'; Required = $true; Danger = $true
        Find = @{ Type = 'Id'; Id = 'submit'; ControlTypes = @('Button') }
        ExpectedName = '^Save transaction$'; ExpectedPatterns = @('Invoke'); Evidence = '04,06,07,08' }

    @{ Key = 'saveOrShare'; Label = 'Save or share (split/menu button)'; Category = 'Actions'; Required = $true; Danger = $true
        Find = @{ Type = 'Name'; NameRegex = '^Save or share transaction$'; ControlTypes = @('Button') }
        ExpectedPatterns = @('ExpandCollapse'); Evidence = '04,06,07,08'
        Note = 'AutomationId is state-dependent: submitSend (empty form) vs generateEinvoice (items present).' }

    @{ Key = 'print'; Label = 'Print (inside Save-or-share menu)'; Category = 'Actions'; Required = $false; Danger = $true; MenuOnly = $true
        Find = @{ Type = 'Id'; Id = 'submitPrint'; ControlTypes = @('MenuItem') }
        ExpectedName = '^Print'; ExpectedPatterns = @('Invoke'); Evidence = '10' }

    @{ Key = 'saveAndNew'; Label = 'Save & New (inside menu)'; Category = 'Actions'; Required = $false; Danger = $true; MenuOnly = $true
        Find = @{ Type = 'Id'; Id = 'submitNew'; ControlTypes = @('MenuItem') }
        ExpectedName = '^Save & New'; ExpectedPatterns = @('Invoke'); Evidence = '10' }

    @{ Key = 'share'; Label = 'Share (inside menu)'; Category = 'Actions'; Required = $false; Danger = $true; MenuOnly = $true
        Find = @{ Type = 'Id'; Id = 'submitSend'; ControlTypes = @('MenuItem') }
        ExpectedName = '^Share'; ExpectedPatterns = @('Invoke'); Evidence = '10' }

    @{ Key = 'eInvoice'; Label = 'Generate e-Invoice (inside menu)'; Category = 'Actions'; Required = $false; Danger = $true; MenuOnly = $true
        Find = @{ Type = 'Id'; Id = 'generateEinvoice'; ControlTypes = @('MenuItem') }
        ExpectedName = '^Generate e-Invoice'; ExpectedPatterns = @('Invoke'); Evidence = '10' }

    @{ Key = 'eWayBill'; Label = 'Generate e-Way Bill (inside menu)'; Category = 'Actions'; Required = $false; Danger = $true; MenuOnly = $true
        Find = @{ Type = 'Id'; Id = 'generateEWB'; ControlTypes = @('MenuItem') }
        ExpectedName = '^Generate e-Way Bill'; ExpectedPatterns = @('Invoke'); Evidence = '10' }

    @{ Key = 'closeWindow'; Label = 'Close transaction window (acts as Cancel)'; Category = 'Actions'; Required = $false; Danger = $true
        Find = @{ Type = 'Name'; NameRegex = '^Close transaction window$'; ControlTypes = @('Image', 'Button') }
        ExpectedPatterns = @('Invoke'); Evidence = '04,06,07,08'
        Note = 'There is no Cancel button. Whether closing a dirty form asks for confirmation is unknown.' }

    @{ Key = 'closeTab'; Label = 'Close transaction tab'; Category = 'Actions'; Required = $false; Danger = $true
        Find = @{ Type = 'Name'; NameRegex = '^Close transaction tab'; ControlTypes = @('Image', 'Button') }
        ExpectedPatterns = @('Invoke'); Evidence = '04,06,07,08' }

    @{ Key = 'txnSettings'; Label = 'Transaction settings icon (must never be used)'; Category = 'Actions'; Required = $false; Danger = $true
        Find = @{ Type = 'Id'; Id = 'settingIcon'; ControlTypes = @('Image', 'Button') }
        ExpectedPatterns = @('Invoke'); Evidence = '04,06,07,08' }
)

# Per-row columns of the line item table. {N} = row index (0-based).
$script:RowColumns = @(
    @{ Col = 'item'; Label = 'Item selector'; Required = $true; IdRegex = '^salePurchaseItemDropdown{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'qty'; Label = 'Quantity'; Required = $true; IdRegex = '^qty{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'unit'; Label = 'Unit'; Required = $false; IdRegex = '^ddUnitInput-\d+-{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'rate'; Label = 'Price / unit (rate)'; Required = $true; IdRegex = '^priceUnit{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'discountPercent'; Label = 'Discount %'; Required = $false; Position = 'BetweenRateAndDiscountAmount'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'discountAmount'; Label = 'Discount amount'; Required = $false; IdRegex = '^discountAmount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'taxPercent'; Label = 'Tax % selector'; Required = $true; IdRegex = '^search-box-taxPercent{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'taxAmount'; Label = 'Tax amount'; Required = $false; IdRegex = '^taxAmount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Col = 'amount'; Label = 'Line amount'; Required = $true; IdRegex = '^amount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
)
$script:RowIndexRegexes = @(
    '^salePurchaseItemDropdown(\d+)$', '^qty(\d+)$', '^priceUnit(\d+)$', '^discountAmount(\d+)$',
    '^taxAmount(\d+)$', '^amount(\d+)$', '^search-box-taxPercent(\d+)$', '^ddUnitInput-\d+-(\d+)$'
)

# AutomationIds that were identical in every explorer stage where the sale form was visible.
$script:ObservedStableIds = @(
    'salePurchasePartyDropdown', 'search-box-placeOfSupply', 'btn-sale-form-add-row', 'submit', 'settingIcon',
    'submitPrint', 'submitNew', 'generateEWB'
)
$script:ObservedStableIdRegex = '^(salePurchaseItemDropdown|qty|priceUnit|discountAmount|taxAmount|amount)\d+$|^search-box-taxPercent\d+$|^ddUnitInput-\d+-\d+$'
# AutomationIds whose meaning depends on form state (same ID, different control / different ID, same control).
$script:StateDependentIds = @('submitSend', 'generateEinvoice')
# AutomationIds generated at runtime (unsafe as locators).
$script:VolatileIdRegex = '^(radix-|react-autowhatever|mui-|:r[0-9a-z]+:|jss)|^\d+$'

# Known UI labels that are safe to show in output (everything else is masked by default).
$script:KnownLabels = @(
    'VyaparApp', 'Home', 'Parties', 'Items', 'Sale', 'Sale Invoices', 'Estimate/ Quotation', 'Proforma Invoice',
    'Payment-In', 'Sale Order', 'Delivery Challan', 'Sale Return/ Credit Note', 'Vyapar POS', 'Purchase & Expense',
    'Grow Your Business', 'Cash & Bank', 'Reports', 'Sync, Share & Backup', 'Utilities', 'Settings', 'Plans & Pricing',
    'Add Sale from top navigation', 'Add Purchase', 'Add Sale', 'Open new transaction tab', 'Search by Name/Phone *',
    'Search by Name/Phone', 'Customer *', 'Phone No.', 'Customer phone number input', 'Invoice Number', 'Invoice Date',
    'DD/MM/YYYY', 'State of supply', 'Select', 'Item name field', 'Unit', 'Tax amount', 'Amount', 'ITEM', 'QTY', 'UNIT',
    'PRICE/UNIT', 'DISCOUNT', 'TAX', 'AMOUNT', 'TOTAL', 'Total', '%', '#', 'Round Off', 'Round off amount',
    'Total transaction amount', 'Received', 'Received amount', 'Balance', 'Balance amount', 'Payment Type',
    'Add Payment type', 'Cash', 'Credit', 'Mark transaction as fully paid', 'Save transaction',
    'Save or share transaction', 'Share', 'PRINT', 'Print PRINT', 'Share Share', 'Save & New SAVE & NEW', 'SAVE & NEW',
    'Generate e-Invoice in Sale form', 'Generate e-Way Bill in Sale form', 'Add a new invoice item',
    'Remove item discount column', 'Close transaction window', 'Open transaction settings from tab bar',
    'Select business firm', 'Open firm selection dropdown', 'Transaction form title', 'ADD DOCUMENT',
    'ADD TERMS & CONDITIONS', 'Add description to transaction', 'Add image to transaction',
    'Add document to transaction', 'Chrome Legacy Window'
)
$script:KnownLabelRegexes = @(
    '^Close transaction tab to ', '^Toggle between price with tax', '^Enable or disable round off',
    '^Open Anything \(Ctrl\+F\)', '^Add terms and conditions to', '^(Sale|Purchase|Estimate|Proforma|Sale Order|Delivery Challan|Payment-In)[A-Za-z /]* #\d+$'
)
$script:KnownLabelSet = New-Object 'System.Collections.Generic.HashSet[string]'
foreach ($l in $script:KnownLabels) { [void]$script:KnownLabelSet.Add($l) }

function Test-KnownLabel {
    param([string]$Text)
    if ($script:KnownLabelSet.Contains($Text)) { return $true }
    foreach ($r in $script:KnownLabelRegexes) { if ($Text -match $r) { return $true } }
    return $false
}
