# Calc.ps1 - invoice calculation, independent of Vyapar. Pure functions.
# Rules and their evidence:
#   amount = qty x rate                                     VERIFIED live (2 x 100 = 200, no tax, no discount)
#   discount: amount field if given, else rate% of base       INFERRED (Vyapar line layout: % and AMOUNT columns)
#   tax on (base - discount) when price is "Without Tax"      INFERRED (standard GST; header "Without Tax" observed)
#   round-off to nearest 1 when the Round Off box is checked  INFERRED (Settings > Transaction: Nearest, to 1)

function ConvertTo-Num {
    param([string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
    $t = ($Text -replace '[^\d\.\-]', '')
    if ($t -eq '' -or $t -eq '-' -or $t -eq '.') { return $null }
    $d = 0.0
    if ([double]::TryParse($t, [System.Globalization.NumberStyles]::Float, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$d)) { return $d }
    return $null
}

function Get-TaxPercent {
    param([string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text) -or $Text.Trim() -match '^(NONE|Select|Exempted|0)$') { return 0.0 }
    $m = [regex]::Match($Text, '(\d+(\.\d+)?)\s*%')
    if ($m.Success) { return [double]$m.Groups[1].Value }
    return $null
}

function Get-ExpectedLine {
    param($Qty, $Rate, $DiscountPercent, $DiscountAmount, $TaxPercent, [bool]$PriceIncludesTax = $false)
    if ($null -eq $Qty -or $null -eq $Rate) { return @{ Ok = $false; Detail = 'quantity or rate missing' } }
    if ($null -eq $TaxPercent) { return @{ Ok = $false; Detail = 'tax rate not understood' } }
    $base = [double]$Qty * [double]$Rate
    $disc = 0.0
    if ($null -ne $DiscountAmount) { $disc = [double]$DiscountAmount } elseif ($null -ne $DiscountPercent) { $disc = $base * [double]$DiscountPercent / 100.0 }
    $taxable = $base - $disc
    if ($PriceIncludesTax) { $tax = $taxable - ($taxable / (1.0 + [double]$TaxPercent / 100.0)); $amount = $taxable }
    else { $tax = $taxable * [double]$TaxPercent / 100.0; $amount = $taxable + $tax }
    return @{ Ok = $true; Base = [math]::Round($base, 2); Discount = [math]::Round($disc, 2); Tax = [math]::Round($tax, 2); Amount = [math]::Round($amount, 2) }
}

function Get-ExpectedTotal {
    param([double[]]$LineAmounts, [bool]$RoundOffEnabled)
    $sum = 0.0; foreach ($a in $LineAmounts) { $sum += $a }
    $sum = [math]::Round($sum, 2)
    $total = $sum
    if ($RoundOffEnabled) { $total = [math]::Round($sum, 0, [System.MidpointRounding]::AwayFromZero) }
    return @{ Sum = $sum; RoundOff = [math]::Round($total - $sum, 2); Total = $total }
}

function Test-AmountEqual { param($A, $B) return ($null -ne $A -and $null -ne $B -and [math]::Abs([double]$A - [double]$B) -lt 0.005) }
