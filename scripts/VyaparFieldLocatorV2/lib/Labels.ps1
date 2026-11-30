# Labels.ps1 - Vyapar UI labels that are safe to print. Anything else is masked by Protect-Text.
# Collected from the full audit (Vyapar 37.1.0). No business data in this list.

$script:KnownLabels = @(
    'VyaparApp', 'Home', 'Parties', 'Items', 'Sale', 'Purchase', 'Expense', 'Payment-In', 'Payment-Out',
    'Sale Invoices', 'Estimate/ Quotation', 'Proforma Invoice', 'Sale Order', 'Delivery Challan', 'Sale Return/ Credit Note',
    'Vyapar POS', 'Purchase & Expense', 'Grow Your Business', 'Cash & Bank', 'Reports', 'Sync, Share & Backup', 'Utilities',
    'Settings', 'Plans & Pricing', 'Add Sale from top navigation', 'Add Purchase', 'Add Sale', 'Open new transaction tab',
    'Search by Name/Phone *', 'Search by Name/Phone', 'Customer *', 'Party', 'Phone No.', 'Customer phone number input',
    'Invoice Number', 'Invoice Date', 'Bill Number', 'Bill Date', 'Expense No', 'Expense Category', 'Receipt No', 'Date',
    'DD/MM/YYYY', 'State of supply', 'Select', 'Item name field', 'Unit', 'Tax amount', 'Amount', 'ITEM', 'QTY', 'UNIT',
    'PRICE/UNIT', 'DISCOUNT', 'TAX', 'AMOUNT', 'TOTAL', 'Total', '%', '#', 'Round Off', 'Round off amount',
    'Total transaction amount', 'Received', 'Received amount', 'Paid', 'Balance', 'Balance amount', 'Payment Type',
    'Add Payment type', 'Cash', 'Credit', 'GST', 'Mark transaction as fully paid', 'Save transaction',
    'Save or share transaction', 'Share', 'PRINT', 'Print PRINT', 'Share Share', 'Save & New SAVE & NEW', 'SAVE & NEW',
    'Generate e-Invoice in Sale form', 'Generate e-Way Bill in Sale form', 'Add a new invoice item',
    'Remove item discount column', 'Close transaction window', 'Open transaction settings from tab bar',
    'Select business firm', 'Open firm selection dropdown', 'Transaction form title', 'ADD DOCUMENT', 'ADD DESCRIPTION',
    'ADD TERMS & CONDITIONS', 'Add description to transaction', 'Add image to transaction', 'Add document to transaction',
    'Add terms and conditions to transaction', 'Upload Purchase Bill', 'Upload Bill', 'Got It!',
    'Upload OCR bill from transaction form', 'Chrome Legacy Window',
    'Add Party', 'Edit Party', 'Party Name *', 'GSTIN', 'Phone Number', 'GST & Address', 'Credit & Balance', 'Additional Fields',
    'GST type', 'GST Type', 'State', 'Email ID', 'Billing Address', 'Shipping Address', 'Show Detailed Address',
    'Show detailed billing address fields', 'Cancel billing address edit', 'Save billing address', 'Enable shipping address',
    'Save party', 'Save party and add a new one', 'Open party settings', 'Close Add Party dialog',
    'Add Item', 'Edit Item', 'Product', 'Service', 'Item Name', 'Item HSN', 'Category', 'Item Code', 'Assign Code',
    'Select Unit', 'Add Item Image', 'Pricing', 'Stock', 'Sale Price', 'Without Tax', 'With Tax', 'Disc. On Sale Pric...',
    'Percentage', 'Add Wholesale Price', 'Purchase Price', 'Taxes', 'Tax Rate', 'Tax Rate None', 'None', 'Save & New', 'Save',
    'Opening Quantity', 'At Price', 'As Of Date', 'Min Stock To Maintain', 'Location',
    'Stock Adjustment', 'Add Stock', 'Reduce Stock', 'Adjustment Date', 'Total Qty', 'Details', 'X',
    'Vyapar', 'Ok', 'OK', 'Cancel', 'Close Sale', 'Close Purchase', 'Close Expense',
    'Current changes will be discarded. Do you wish to continue?', 'Current changes will be discarded. Do you want to continue?',
    'SHORTCUTS', 'Select Report Options', 'Generate Report', 'Keyboard Shortcuts'
)
$script:KnownLabelRegexes = @(
    # only generic tab names; once a party is chosen the tab is named after the PARTY (privacy fix, exp2)
    '^Close transaction tab to (Sale|Purchase|Expense|Estimate|Proforma Invoice|Sale Order|Delivery Challan|Payment-In|Payment-Out)[A-Za-z /]* #\d+$', '^Toggle between price with tax', '^Enable or disable round off',
    '^Open Anything \(Ctrl\+F\)', '^(Sale|Purchase|Expense|Estimate|Proforma Invoice|Sale Order|Delivery Challan|Payment-In|Payment-Out)[A-Za-z /]* #\d+$'
)
$script:KnownLabelSet = New-Object 'System.Collections.Generic.HashSet[string]'
foreach ($l in $script:KnownLabels) { [void]$script:KnownLabelSet.Add($l) }

function Test-KnownLabel {
    param([string]$Text)
    if ($script:KnownLabelSet.Contains($Text)) { return $true }
    foreach ($r in $script:KnownLabelRegexes) { if ($Text -match $r) { return $true } }
    return $false
}
