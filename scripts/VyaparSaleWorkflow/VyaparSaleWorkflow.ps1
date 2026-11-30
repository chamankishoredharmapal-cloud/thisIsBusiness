# VyaparSaleWorkflow.ps1 - loader. Dot-source this file to get the workflow API:
#   $wf = New-SaleWorkflow -Adapter (New-LiveAdapter) -Config @{ KillFile = '...' }
#   Open-SaleForm $wf ; Select-SaleFirm $wf ; Select-ExistingCustomer $wf 'name' ; Select-ExistingItem $wf 'item' 0
#   Set-LineQuantity $wf 0 2 ; Read-SaleLine $wf 0 ; Test-SaleLines $wf ; Test-SaleTotal $wf ; Complete-ForApproval $wf
# Reuses VyaparFieldLocatorV2 (read-only locator) - it is not copied or modified here.
$v2 = Join-Path (Split-Path -Parent $PSScriptRoot) 'VyaparFieldLocatorV2'
foreach ($lib in @('Common.ps1', 'Labels.ps1', 'Target.ps1', 'Capture.ps1', 'Engine.ps1', 'Modules.ps1', 'Dialogs.ps1', 'Visual.ps1')) { . (Join-Path $v2 ('lib\' + $lib)) }
foreach ($lib in @('State.ps1', 'Guard.ps1', 'Select.ps1', 'Calc.ps1', 'Observe.ps1', 'Input.ps1', 'Adapters.ps1', 'Workflow.ps1')) { . (Join-Path $PSScriptRoot ('lib\' + $lib)) }
# V2 settings used during analysis: raw values are needed in memory for read-back; everything persisted is masked here.
$script:RevealValues = $true
$script:Quiet = $true
