# Modules.ps1 - what each Vyapar form looks like (Vyapar 37.1.0), derived from captured evidence:
#   EX  = VyaparExplorer run-20261124-182858 (sale form, names largely unmasked)
#   FA  = full-audit ui-trees (masked; captured 2026-11-24)
#   INF = inferred, NO captured evidence (Payment-Out) - must be confirmed live before use
# Field: Key, Label, Safety, Required, Conditional, MenuOnly, Scope, Find (one or more rules, tried in order),
#        ExpectedPatterns, ExpectedName, DisplayText, Evidence, Note.

function New-Rule { param([hashtable]$H) return $H }

function Get-TxnHeaderFields {
    param([string]$Ev)
    return @(
        @{ Key = 'formTab'; Label = 'Transaction tab label'; Safety = 'display'; Find = @(@{ Type = 'Name'; NameRegex = '^[A-Za-z /-]+ #\d+$'; ControlTypes = @('Text') }); AllowNameRegex = '^[A-Za-z /-]+ #\d+$'; Evidence = $Ev }
        @{ Key = 'firmSelector'; Label = 'Business firm selector'; Safety = 'selector'; Conditional = 'firm selector was absent in one explorer snapshot'; Find = @(@{ Type = 'Name'; NameRegex = '^Select business firm$'; ControlTypes = @('Button') }); ExpectedPatterns = @('Invoke'); DisplayText = 'DescendantText'; Evidence = $Ev; Note = 'Multi Firm is ON (2 firms): the selected firm must be verified before any entry.' }
        @{ Key = 'firmDropdown'; Label = 'Firm dropdown button'; Safety = 'selector'; Conditional = 'with firmSelector'; Find = @(@{ Type = 'Name'; NameRegex = '^Open firm selection dropdown$'; ControlTypes = @('Button') }); ExpectedPatterns = @('ExpandCollapse'); Evidence = $Ev }
        @{ Key = 'newTab'; Label = 'Open new transaction tab (Ctrl+T)'; Safety = 'navigation'; Find = @(@{ Type = 'Name'; NameRegex = '^Open new transaction tab$'; ControlTypes = @('Button') }); Evidence = $Ev }
        @{ Key = 'closeTab'; Label = 'Close transaction tab (Esc)'; Safety = 'discard'; Find = @(@{ Type = 'Name'; NameRegex = '^Close transaction tab'; ControlTypes = @('Image', 'Button') }); Evidence = $Ev; Note = 'Shows a discard confirmation whose OK button has default focus.' }
        @{ Key = 'closeWindow'; Label = 'Close transaction window'; Safety = 'discard'; Find = @(@{ Type = 'Name'; NameRegex = '^Close transaction window$'; ControlTypes = @('Image', 'Button') }); Evidence = $Ev }
        @{ Key = 'txnSettings'; Label = 'Transaction settings icon'; Safety = 'settings'; Find = @(@{ Type = 'Id'; Id = 'settingIcon'; ControlTypes = @('Image', 'Button') }); Evidence = $Ev }
    )
}

function Get-TxnFooterFields {
    param([string]$Ev, [bool]$PaymentConditional, [bool]$HasLineTable)
    $payCond = $null; if ($PaymentConditional) { $payCond = 'appears after an item line exists (sale)' }
    $f = @()
    if ($HasLineTable) {
        $f += @{ Key = 'lineItemTable'; Label = 'Line item table'; Safety = 'structure'; Required = $true; Find = @(@{ Type = 'ClassToken'; ClassRegex = '\slineItemTableContainer(\s|$)'; ControlTypes = @('Table', 'DataGrid') }); ExpectedPatterns = @('Grid'); Evidence = $Ev }
        $f += @{ Key = 'priceTaxToggle'; Label = 'Price with/without tax toggle'; Safety = 'toggle'; Find = @(@{ Type = 'Name'; NameRegex = '^Toggle between price with tax'; ControlTypes = @('Button') }); Evidence = $Ev; Note = 'Changes how every rate is interpreted.' }
        $f += @{ Key = 'removeDiscountColumn'; Label = 'Remove item discount column'; Safety = 'settings'; Find = @(@{ Type = 'Name'; NameRegex = '^Remove item discount column$'; ControlTypes = @('Button') }); Evidence = $Ev }
    }
    $f += @(
        @{ Key = 'addRow'; Label = 'Add row'; Safety = 'entry'; Find = @(@{ Type = 'Id'; Id = 'btn-sale-form-add-row'; ControlTypes = @('Button') }); ExpectedName = '^Add a new invoice item$'; Evidence = $Ev }
        @{ Key = 'roundOffToggle'; Label = 'Round-off checkbox'; Safety = 'toggle'; Find = @(@{ Type = 'Name'; NameRegex = '^Enable or disable round off'; ControlTypes = @('CheckBox') }); ExpectedPatterns = @('Toggle'); Evidence = $Ev }
        @{ Key = 'roundOffAmount'; Label = 'Round-off amount'; Safety = 'entry'; Find = @(@{ Type = 'Name'; NameRegex = '^Round off amount$'; ControlTypes = @('Edit') }); ExpectedPatterns = @('Value'); Evidence = $Ev }
        @{ Key = 'total'; Label = 'Total transaction amount'; Safety = 'display'; Required = $true; Find = @(@{ Type = 'Name'; NameRegex = '^Total transaction amount$'; ControlTypes = @('Edit') }); ExpectedPatterns = @('Value'); Evidence = $Ev; Note = 'Writable when empty, read-only once items exist. Treat as display only.' }
        @{ Key = 'paymentType'; Label = 'Payment type selector'; Safety = 'selector'; Conditional = $payCond; Find = @(@{ Type = 'LabelContainer'; LabelRegex = '^Payment Type$'; ControlTypes = @('Button', 'ComboBox'); MaxUp = 4 }); ExpectedPatterns = @('ExpandCollapse'); DisplayText = 'Name'; Evidence = $Ev; Note = 'Button name is the CURRENT payment type.' }
        @{ Key = 'descriptionBtn'; Label = 'Add description'; Safety = 'entry'; Find = @(@{ Type = 'Name'; NameRegex = '^Add description to transaction$'; ControlTypes = @('Button') }); Evidence = $Ev }
        @{ Key = 'imageBtn'; Label = 'Add image'; Safety = 'external'; Find = @(@{ Type = 'Name'; NameRegex = '^Add image to transaction$'; ControlTypes = @('Button') }); Evidence = $Ev }
        @{ Key = 'documentBtn'; Label = 'Add document'; Safety = 'external'; Find = @(@{ Type = 'Name'; NameRegex = '^Add document to transaction$'; ControlTypes = @('Button') }); Evidence = $Ev }
        @{ Key = 'save'; Label = 'Save (Ctrl+S)'; Safety = 'commit'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'submit'; ControlTypes = @('Button') }); ExpectedName = '^Save transaction$'; Evidence = $Ev; Note = 'May auto-message the party (Transaction Message settings ON).' }
        @{ Key = 'saveOrShare'; Label = 'Save-or-share menu button'; Safety = 'commit'; Required = $true; Find = @(@{ Type = 'Name'; NameRegex = '^Save or share transaction$'; ControlTypes = @('Button') }); Evidence = $Ev }
        @{ Key = 'menuPrint'; Label = 'Print (menu)'; Safety = 'commit'; MenuOnly = $true; Scope = 'Global'; Find = @(@{ Type = 'Id'; Id = 'submitPrint'; ControlTypes = @('MenuItem') }); ExpectedName = '^Print'; Evidence = 'EX' }
        @{ Key = 'menuSaveNew'; Label = 'Save & New (menu)'; Safety = 'commit'; MenuOnly = $true; Scope = 'Global'; Find = @(@{ Type = 'Id'; Id = 'submitNew'; ControlTypes = @('MenuItem') }); ExpectedName = '^Save & New'; Evidence = 'EX' }
        @{ Key = 'menuShare'; Label = 'Share (menu)'; Safety = 'commit'; MenuOnly = $true; Scope = 'Global'; Find = @(@{ Type = 'Id'; Id = 'submitSend'; ControlTypes = @('MenuItem') }); ExpectedName = '^Share'; Evidence = 'EX' }
        @{ Key = 'menuEInvoice'; Label = 'Generate e-Invoice (menu)'; Safety = 'commit'; MenuOnly = $true; Scope = 'Global'; Find = @(@{ Type = 'Id'; Id = 'generateEinvoice'; ControlTypes = @('MenuItem') }); ExpectedName = '^Generate e-Invoice'; Evidence = 'EX' }
        @{ Key = 'menuEWayBill'; Label = 'Generate e-Way Bill (menu)'; Safety = 'commit'; MenuOnly = $true; Scope = 'Global'; Find = @(@{ Type = 'Id'; Id = 'generateEWB'; ControlTypes = @('MenuItem') }); ExpectedName = '^Generate e-Way Bill'; Evidence = 'EX' }
    )
    return $f
}

$script:SaleRowColumns = @(
    @{ Key = 'item'; Label = 'Item selector'; Safety = 'selector'; Required = $true; IdRegex = '^salePurchaseItemDropdown{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'qty'; Label = 'Quantity'; Safety = 'entry'; Required = $true; IdRegex = '^qty{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'unit'; Label = 'Unit'; Safety = 'selector'; IdRegex = '^ddUnitInput-\d+-{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'rate'; Label = 'Price/unit'; Safety = 'entry'; Required = $true; IdRegex = '^priceUnit{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'discountPercent'; Label = 'Discount %'; Safety = 'entry'; Position = 'BetweenRateAndDiscountAmount'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'discountAmount'; Label = 'Discount amount'; Safety = 'entry'; IdRegex = '^discountAmount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'taxPercent'; Label = 'Tax % selector'; Safety = 'selector'; Required = $true; IdRegex = '^search-box-taxPercent{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'taxAmount'; Label = 'Tax amount'; Safety = 'display'; IdRegex = '^taxAmount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'amount'; Label = 'Line amount'; Safety = 'entry'; Required = $true; IdRegex = '^amount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
)
$script:ExpenseRowColumns = @(
    @{ Key = 'item'; Label = 'Expense item'; Safety = 'selector'; Required = $true; IdRegex = '^salePurchaseItemDropdown{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'qty'; Label = 'Quantity'; Safety = 'entry'; Required = $true; IdRegex = '^qty{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'rate'; Label = 'Price/unit'; Safety = 'entry'; Required = $true; IdRegex = '^priceUnit{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
    @{ Key = 'amount'; Label = 'Amount'; Safety = 'entry'; Required = $true; IdRegex = '^amount{N}$'; ControlTypes = @('Edit'); ExpectedPatterns = @('Value') }
)

function Get-ModuleSpecs {
    $partyRule = @{ Type = 'Id'; Id = 'salePurchasePartyDropdown'; ControlTypes = @('Edit') }
    $phoneRules = @(@{ Type = 'NamedGroupChild'; GroupNameRegex = '^Customer phone number input$'; ControlTypes = @('Edit') }, @{ Type = 'LabelInside'; LabelRegex = '^Phone No\.$'; ControlTypes = @('Edit') })
    $stateRule = @{ Type = 'Id'; Id = 'search-box-placeOfSupply'; ControlTypes = @('Edit') }

    $sale = @{ Module = 'Sale'; Evidence = 'EX stages 04/06/07/08 + FA 00/90'; Container = 'MuiDialog'; Signature = @{ Title = '^Sale$'; AllIds = @('salePurchasePartyDropdown') }
        Rows = $script:SaleRowColumns
        TabOrder = @('partyField', 'partyPhone', 'invoiceNumber', 'invoiceDate', 'stateOfSupply', 'row0.item', 'row0.qty', 'row0.unit', 'row0.rate', 'row0.discountPercent', 'row0.discountAmount', 'row0.taxPercent', 'row0.amount', 'row1.item', 'addRow')
        TabOrderEvidence = 'VERIFIED live 2026-11-24 (logs/focus-sale-form-tab-order.csv)'
        Fields = @(Get-TxnHeaderFields -Ev 'EX+FA') + @(
            @{ Key = 'creditCashSwitch'; Label = 'Credit/Cash switch'; Safety = 'toggle'; Find = @(@{ Type = 'ClassToken'; ClassRegex = '\sMuiSwitch-input'; ControlTypes = @('CheckBox') }, @{ Type = 'LabelRight'; LabelRegex = '^Credit$'; ControlTypes = @('CheckBox') }); ExpectedPatterns = @('Toggle'); Evidence = 'EX+FA'; Note = 'Unlabelled; Off = Credit observed with "Cash Sale by default" OFF (INFERRED mapping).' }
            @{ Key = 'partyField'; Label = 'Customer search'; Safety = 'selector'; Required = $true; Find = @($partyRule); ExpectedPatterns = @('Value'); Evidence = 'EX+FA'; Note = 'Autosuggest. Block New Parties is OFF: unmatched text may create a party at save.' }
            @{ Key = 'partyPhone'; Label = 'Customer phone'; Safety = 'entry'; Find = $phoneRules; ExpectedPatterns = @('Value'); Evidence = 'EX+FA' }
            @{ Key = 'invoiceNumber'; Label = 'Invoice number'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Invoice Number$'; ControlTypes = @('Edit') }); ExpectedPatterns = @('Value'); Evidence = 'EX+FA' }
            @{ Key = 'invoiceDate'; Label = 'Invoice date'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Invoice Date$'; ControlTypes = @('Edit') }); ExpectedPatterns = @('Value', 'ExpandCollapse'); Evidence = 'EX+FA' }
            @{ Key = 'stateOfSupply'; Label = 'State of supply'; Safety = 'selector'; Find = @($stateRule); Evidence = 'EX+FA' }
            @{ Key = 'received'; Label = 'Received amount'; Safety = 'entry'; Conditional = 'appears after an item line exists'; Find = @(@{ Type = 'Name'; NameRegex = '^Received amount$'; ControlTypes = @('Edit') }); Evidence = 'EX' }
            @{ Key = 'fullyPaid'; Label = 'Mark fully paid'; Safety = 'toggle'; Conditional = 'appears after an item line exists'; Find = @(@{ Type = 'Name'; NameRegex = '^Mark transaction as fully paid$'; ControlTypes = @('CheckBox') }); Evidence = 'EX' }
            @{ Key = 'balance'; Label = 'Balance (display)'; Safety = 'display'; Conditional = 'appears after an item line exists'; Find = @(@{ Type = 'Name'; NameRegex = '^Balance amount$'; ControlTypes = @('StatusBar', 'Text', 'Group') }); DisplayText = 'DescendantText'; Evidence = 'EX' }
        ) + @(Get-TxnFooterFields -Ev 'EX+FA' -PaymentConditional $true -HasLineTable $true)
    }

    $purchase = @{ Module = 'Purchase'; Evidence = 'FA 91 (blank form)'; Container = 'MuiDialog'; Signature = @{ Title = '^Purchase$'; AllIds = @('salePurchasePartyDropdown') }
        Rows = $script:SaleRowColumns
        TabOrder = @('partyField', 'partyPhone', 'billNumber', 'billDate', 'stateOfSupply', 'row0.item')
        TabOrderEvidence = 'INFERRED from the sale form (same component); not recorded'
        Fields = @(Get-TxnHeaderFields -Ev 'FA') + @(
            @{ Key = 'partyField'; Label = 'Party (supplier) search'; Safety = 'selector'; Required = $true; Find = @($partyRule); ExpectedPatterns = @('Value'); Evidence = 'FA' }
            @{ Key = 'partyPhone'; Label = 'Party phone'; Safety = 'entry'; Find = $phoneRules; Evidence = 'FA' }
            @{ Key = 'billNumber'; Label = 'Bill number (manual)'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Bill Number$'; ControlTypes = @('Edit') }); ExpectedPatterns = @('Value'); Evidence = 'FA'; Note = 'Empty by default (not auto-numbered).' }
            @{ Key = 'billDate'; Label = 'Bill date'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Bill Date$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'stateOfSupply'; Label = 'State of supply'; Safety = 'selector'; Find = @($stateRule); Evidence = 'FA' }
            @{ Key = 'uploadBill'; Label = 'Upload OCR bill'; Safety = 'external'; Find = @(@{ Type = 'Id'; Id = 'upload-bill-cta'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'paid'; Label = 'Paid amount'; Safety = 'entry'; Conditional = 'label/appearance not observed for purchase (INFERRED)'; Find = @(@{ Type = 'Name'; NameRegex = '^(Paid|Paid amount|Received amount)$'; ControlTypes = @('Edit') }); Evidence = 'INF' }
            @{ Key = 'balance'; Label = 'Balance (display)'; Safety = 'display'; Conditional = 'appears after an item line exists (INFERRED)'; Find = @(@{ Type = 'Name'; NameRegex = '^Balance amount$'; ControlTypes = @('StatusBar', 'Text', 'Group') }); DisplayText = 'DescendantText'; Evidence = 'INF' }
        ) + @(Get-TxnFooterFields -Ev 'FA' -PaymentConditional $false -HasLineTable $true)
    }

    $payFields = {
        param([string]$Ev, [string]$AmountLabel)
        return @(
            @{ Key = 'firmSelector'; Label = 'Business firm selector'; Safety = 'selector'; Conditional = 'multi-firm only'; Find = @(@{ Type = 'Name'; NameRegex = '^Select business firm$'; ControlTypes = @('Button') }); DisplayText = 'DescendantText'; Evidence = $Ev }
            @{ Key = 'firmDropdown'; Label = 'Firm dropdown'; Safety = 'selector'; Conditional = 'multi-firm only'; Find = @(@{ Type = 'Name'; NameRegex = '^Open firm selection dropdown$'; ControlTypes = @('Button') }); Evidence = $Ev }
            @{ Key = 'partyField'; Label = 'Party search'; Safety = 'selector'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'salePurchasePartyDropdown'; ControlTypes = @('Edit') }); ExpectedPatterns = @('Value'); Evidence = $Ev }
            @{ Key = 'paymentType'; Label = 'Payment type'; Safety = 'selector'; Required = $true; Find = @(@{ Type = 'LabelContainer'; LabelRegex = '^Payment Type$'; ControlTypes = @('Button', 'ComboBox'); MaxUp = 4 }); DisplayText = 'Name'; Evidence = $Ev }
            @{ Key = 'descriptionBtn'; Label = 'Add description'; Safety = 'entry'; Find = @(@{ Type = 'Name'; NameRegex = '^ADD DESCRIPTION$'; ControlTypes = @('Button') }); Evidence = $Ev }
            @{ Key = 'receiptNo'; Label = 'Receipt number'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Receipt No$'; ControlTypes = @('Edit') }); Evidence = $Ev }
            @{ Key = 'date'; Label = 'Date'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Date$'; ControlTypes = @('Edit') }); Evidence = $Ev; Note = 'AutomationId is runtime-generated (id-<digits>).' }
            @{ Key = 'amount'; Label = $AmountLabel; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = ('^' + $AmountLabel + '$'); ControlTypes = @('Edit') }); Evidence = $Ev }
            @{ Key = 'save'; Label = 'Save'; Safety = 'commit'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'submit'; ControlTypes = @('Button') }); ExpectedName = '^Save transaction$'; Evidence = $Ev }
            @{ Key = 'saveOrShare'; Label = 'Save-or-share'; Safety = 'commit'; Find = @(@{ Type = 'Name'; NameRegex = '^Save or share transaction$'; ControlTypes = @('Button') }); Evidence = $Ev }
        )
    }
    $payIn = @{ Module = 'PaymentIn'; Evidence = 'FA 92 (blank modal), FA 93'; Container = 'MuiDialog'; Signature = @{ Title = '^Payment-In$'; AllIds = @('salePurchasePartyDropdown') }
        TabOrder = @(); TabOrderEvidence = 'not recorded'; Fields = (& $payFields 'FA' 'Received') }
    $payOut = @{ Module = 'PaymentOut'; Evidence = 'NONE - inferred from Payment-In; must be captured live'; Container = 'MuiDialog'; Signature = @{ Title = '^Payment-Out$'; AllIds = @('salePurchasePartyDropdown') }
        TabOrder = @(); TabOrderEvidence = 'not recorded'; Fields = (& $payFields 'INF' '(Paid|Payment|Paid Amount)') }

    $expense = @{ Module = 'Expense'; Evidence = 'FA 94 (blank form)'; Container = 'MuiDialog'; Signature = @{ Title = '^Expense$'; AllIds = @('salePurchasePartyDropdown-expCatergory') }
        Rows = $script:ExpenseRowColumns; TabOrder = @(); TabOrderEvidence = 'not recorded'
        Fields = @(Get-TxnHeaderFields -Ev 'FA') + @(
            @{ Key = 'gstSwitch'; Label = 'GST (ITC) switch'; Safety = 'toggle'; Find = @(@{ Type = 'Id'; Id = 'itc-gst-expense-creation-switch-button'; ControlTypes = @('CheckBox') }); ExpectedPatterns = @('Toggle'); Evidence = 'FA'; Note = 'Turning it on may change the form layout (not observed).' }
            @{ Key = 'category'; Label = 'Expense category'; Safety = 'selector'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'salePurchasePartyDropdown-expCatergory'; ControlTypes = @('Edit') }); Evidence = 'FA'; Note = 'ID contains a Vyapar typo (expCatergory).' }
            @{ Key = 'expenseNo'; Label = 'Expense number'; Safety = 'entry'; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Expense No$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'date'; Label = 'Date'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelRight'; LabelRegex = '^Date$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
        ) + @(Get-TxnFooterFields -Ev 'FA' -PaymentConditional $false -HasLineTable $false)
    }

    $party = @{ Module = 'AddParty'; Evidence = 'FA 20 (blank dialog)'; Container = 'MuiDialog'; Signature = @{ AllIds = @('add-edit-party-dialog-title', 'partyName') }
        TabOrder = @(); TabOrderEvidence = 'not recorded'
        Fields = @(
            @{ Key = 'title'; Label = 'Dialog title'; Safety = 'display'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'add-edit-party-dialog-title'; ControlTypes = @() }); DisplayText = 'Name'; Evidence = 'FA'; Note = 'If the title is "Edit Party" an EXISTING party is open.' }
            @{ Key = 'partyName'; Label = 'Party name *'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'partyName'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'gstin'; Label = 'GSTIN'; Safety = 'entry'; Find = @(@{ Type = 'Id'; Id = 'gstin'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'phoneNo'; Label = 'Phone number'; Safety = 'entry'; Find = @(@{ Type = 'Id'; Id = 'phoneNo'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'tabGst'; Label = 'Tab GST & Address'; Safety = 'navigation'; Find = @(@{ Type = 'Id'; Id = 'add-edit-party-dialog-tab-0'; ControlTypes = @('TabItem') }); Evidence = 'FA' }
            @{ Key = 'tabCredit'; Label = 'Tab Credit & Balance'; Safety = 'navigation'; Find = @(@{ Type = 'Id'; Id = 'add-edit-party-dialog-tab-1'; ControlTypes = @('TabItem') }); Evidence = 'FA'; Note = 'Contains opening balance (not inspected).' }
            @{ Key = 'tabAdditional'; Label = 'Tab Additional Fields'; Safety = 'navigation'; Find = @(@{ Type = 'Id'; Id = 'add-edit-party-dialog-tab-2'; ControlTypes = @('TabItem') }); Evidence = 'FA' }
            @{ Key = 'gstType'; Label = 'GST type'; Safety = 'selector'; Find = @(@{ Type = 'Id'; Id = 'gstTypeDropDown'; ControlTypes = @('ComboBox') }); Evidence = 'FA'; Note = 'Visible on GST & Address tab.' }
            @{ Key = 'state'; Label = 'State'; Safety = 'selector'; Find = @(@{ Type = 'Id'; Id = 'search-box-stateDropDown'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'email'; Label = 'Email'; Safety = 'entry'; Find = @(@{ Type = 'Id'; Id = 'emailId'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'billingAddress'; Label = 'Billing address'; Safety = 'entry'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Billing Address$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'saveBillingAddress'; Label = 'Save billing address (inline)'; Safety = 'commit'; Find = @(@{ Type = 'Name'; NameRegex = '^Save billing address$'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'enableShipping'; Label = 'Enable shipping address'; Safety = 'toggle'; Find = @(@{ Type = 'Name'; NameRegex = '^Enable shipping address$'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'partySettings'; Label = 'Party settings'; Safety = 'settings'; Find = @(@{ Type = 'Id'; Id = 'settingBtn'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'close'; Label = 'Close dialog'; Safety = 'discard'; Find = @(@{ Type = 'Id'; Id = 'close'; ControlTypes = @('Button') }); ExpectedName = '^Close Add Party dialog$'; Evidence = 'FA' }
            @{ Key = 'save'; Label = 'Save party'; Safety = 'commit'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'saveBtn'; ControlTypes = @('Button') }); ExpectedName = '^Save party$'; Evidence = 'FA' }
            @{ Key = 'saveAndNew'; Label = 'Save & New'; Safety = 'commit'; Find = @(@{ Type = 'Id'; Id = 'saveAndNewBtn'; ControlTypes = @('Button') }); Evidence = 'FA' }
        )
    }

    $item = @{ Module = 'AddItem'; Evidence = 'FA 95 (blank panel, Pricing tab)'; Container = 'SidePanel'; Signature = @{ AllIds = @('itemName', 'productToServiceToggle') }
        TabOrder = @(); TabOrderEvidence = 'not recorded'
        Fields = @(
            @{ Key = 'title'; Label = 'Panel title'; Safety = 'display'; Find = @(@{ Type = 'Name'; NameRegex = '^(Add|Edit) Item$'; ControlTypes = @('Text') }); DisplayText = 'Name'; Evidence = 'FA'; Note = '"Edit Item" means an EXISTING item is open.' }
            @{ Key = 'productService'; Label = 'Product/Service switch'; Safety = 'toggle'; Find = @(@{ Type = 'Id'; Id = 'productToServiceToggle'; ControlTypes = @('CheckBox') }); Evidence = 'FA' }
            @{ Key = 'itemName'; Label = 'Item name *'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'itemName'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'itemHSN'; Label = 'HSN'; Safety = 'entry'; Find = @(@{ Type = 'Id'; Id = 'itemHSN'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'category'; Label = 'Category'; Safety = 'selector'; Find = @(@{ Type = 'Id'; Id = 'itemCategory'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'itemCode'; Label = 'Item code'; Safety = 'entry'; Find = @(@{ Type = 'Id'; Id = 'itemCode'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'assignCode'; Label = 'Assign code'; Safety = 'entry'; Find = @(@{ Type = 'Name'; NameRegex = '^Assign Code$'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'selectUnit'; Label = 'Select unit'; Safety = 'selector'; Find = @(@{ Type = 'Name'; NameRegex = '^Select Unit$'; ControlTypes = @('Button') }); Evidence = 'FA'; Note = 'Opens a unit dialog (not inspected).' }
            @{ Key = 'addImage'; Label = 'Add item image'; Safety = 'external'; Find = @(@{ Type = 'Name'; NameRegex = '^Add Item Image$'; ControlTypes = @('Button') }); Evidence = 'FA' }
            @{ Key = 'tabPricing'; Label = 'Pricing tab'; Safety = 'navigation'; Find = @(@{ Type = 'Name'; NameRegex = '^Pricing$'; ControlTypes = @('TabItem') }); Evidence = 'FA' }
            @{ Key = 'tabStock'; Label = 'Stock tab'; Safety = 'navigation'; Find = @(@{ Type = 'Id'; Id = 'stockTab'; ControlTypes = @('TabItem') }); Evidence = 'FA' }
            @{ Key = 'salePrice'; Label = 'Sale price'; Safety = 'entry'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'itemSalePrice'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'salePriceTax'; Label = 'Sale price with/without tax'; Safety = 'selector'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'itemSalePriceTax'; ControlTypes = @('Button') }); DisplayText = 'Name'; Evidence = 'FA' }
            @{ Key = 'saleDiscount'; Label = 'Discount on sale price'; Safety = 'entry'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'discountOnSalePrice'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'discountType'; Label = 'Discount type'; Safety = 'selector'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'itemDiscountType'; ControlTypes = @('Button') }); DisplayText = 'Name'; Evidence = 'FA' }
            @{ Key = 'purchasePrice'; Label = 'Purchase price'; Safety = 'entry'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'itemPurchasePrice'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'purchasePriceTax'; Label = 'Purchase price with/without tax'; Safety = 'selector'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'itemPurchasePriceTax'; ControlTypes = @('Button') }); DisplayText = 'Name'; Evidence = 'FA' }
            @{ Key = 'taxRate'; Label = 'Tax rate'; Safety = 'selector'; Conditional = 'Pricing tab'; Find = @(@{ Type = 'Id'; Id = 'itemTaxRate'; ControlTypes = @('Button') }); DisplayText = 'Name'; Evidence = 'FA' }
            @{ Key = 'openingQty'; Label = 'Opening quantity'; Safety = 'entry'; Conditional = 'Stock tab (seen on screen only)'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Opening Quantity$'; ControlTypes = @('Edit') }); Evidence = 'INF' }
            @{ Key = 'openingAtPrice'; Label = 'Opening stock at price'; Safety = 'entry'; Conditional = 'Stock tab (seen on screen only)'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^At Price$'; ControlTypes = @('Edit') }); Evidence = 'INF' }
            @{ Key = 'asOfDate'; Label = 'As of date'; Safety = 'entry'; Conditional = 'Stock tab (seen on screen only)'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^As Of Date$'; ControlTypes = @('Edit') }); Evidence = 'INF' }
            @{ Key = 'minStock'; Label = 'Min stock to maintain'; Safety = 'entry'; Conditional = 'Stock tab (seen on screen only)'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Min Stock To Maintain$'; ControlTypes = @('Edit') }); Evidence = 'INF' }
            @{ Key = 'location'; Label = 'Location'; Safety = 'entry'; Conditional = 'Stock tab (seen on screen only)'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Location$'; ControlTypes = @('Edit') }); Evidence = 'INF' }
            @{ Key = 'close'; Label = 'Close panel'; Safety = 'discard'; Find = @(@{ Type = 'Id'; Id = 'formCloseIcon'; ControlTypes = @('Button') }); Evidence = 'FA'; Note = 'Esc does NOT close Add Item (verified); close asks the "Vyapar" discard dialog.' }
            @{ Key = 'save'; Label = 'Save item'; Safety = 'commit'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'saveItemBtn'; ControlTypes = @('Button') }); ExpectedName = '^Save$'; Evidence = 'FA'; Note = 'Disabled until required fields are filled.' }
            @{ Key = 'saveAndNew'; Label = 'Save & New item'; Safety = 'commit'; Find = @(@{ Type = 'Id'; Id = 'saveAndNewItemFormBtn'; ControlTypes = @('Button') }); Evidence = 'FA' }
        )
    }

    $adj = @{ Module = 'StockAdjustment'; Evidence = 'FA 96 (blank dialog)'; Container = 'MuiDialog'; Signature = @{ AllIds = @('itemAdjustmentStockToggle') }
        TabOrder = @(); TabOrderEvidence = 'not recorded'
        Fields = @(
            @{ Key = 'title'; Label = 'Dialog title'; Safety = 'display'; Find = @(@{ Type = 'Name'; NameRegex = '^Stock Adjustment$'; ControlTypes = @('Text') }); Evidence = 'FA' }
            @{ Key = 'addReduceToggle'; Label = 'Add/Reduce stock switch'; Safety = 'toggle'; Required = $true; Find = @(@{ Type = 'Id'; Id = 'itemAdjustmentStockToggle'; ControlTypes = @('CheckBox') }); ExpectedPatterns = @('Toggle'); Evidence = 'FA'; Note = 'Off = Add Stock observed (INFERRED mapping). Wrong state reverses the adjustment.' }
            @{ Key = 'itemName'; Label = 'Item (display)'; Safety = 'display'; Required = $true; Find = @(@{ Type = 'TextBelowLabel'; LabelRegex = '^Item Name$'; ControlTypes = @('Text') }); DisplayText = 'Name'; Evidence = 'FA'; Note = 'Item is fixed by the screen the dialog was opened from.' }
            @{ Key = 'adjustmentDate'; Label = 'Adjustment date'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Adjustment Date$'; ControlTypes = @('Edit') }); Evidence = 'FA'; Note = 'AutomationId is runtime-generated.' }
            @{ Key = 'totalQty'; Label = 'Total qty'; Safety = 'entry'; Required = $true; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Total Qty$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'atPrice'; Label = 'At price'; Safety = 'entry'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^At Price$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'details'; Label = 'Details'; Safety = 'entry'; Find = @(@{ Type = 'LabelInside'; LabelRegex = '^Details$'; ControlTypes = @('Edit') }); Evidence = 'FA' }
            @{ Key = 'close'; Label = 'Close (X)'; Safety = 'discard'; Find = @(@{ Type = 'Id'; Id = 'closeAdjustmentDialog'; ControlTypes = @('Image', 'Button') }); Evidence = 'FA' }
            @{ Key = 'save'; Label = 'Save adjustment'; Safety = 'commit'; Required = $true; Find = @(@{ Type = 'Name'; NameRegex = '^Save$'; ControlTypes = @('Button') }); Evidence = 'FA'; Note = 'No AutomationId - located by name inside this dialog only.' }
        )
    }
    return @($sale, $purchase, $payIn, $payOut, $expense, $party, $item, $adj)
}
