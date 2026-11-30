# State.ps1 - workflow context, explicit transaction-safety state machine, structured results.
# No module-level mutable state: everything lives in the $Wf hashtable passed to every function.

function Get-WfTransitions {
    # SAVED exists as a named state but is unreachable in this version (no transition leads to it).
    return @{
        'IDLE'               = @('SALE_OPEN')
        'SALE_OPEN'          = @('CUSTOMER_SELECTED')
        'CUSTOMER_SELECTED'  = @('ITEM_SELECTED')
        'ITEM_SELECTED'      = @('ITEM_SELECTED', 'LINES_VALIDATED')
        'LINES_VALIDATED'    = @('ITEM_SELECTED', 'TOTAL_VERIFIED')
        'TOTAL_VERIFIED'     = @('READY_FOR_APPROVAL')
        'READY_FOR_APPROVAL' = @()
        'SAVED'              = @()
        'FAILED'             = @()
        'ABORTED'            = @()
    }
}

function New-SaleWorkflow {
    param([Parameter(Mandatory = $true)][hashtable]$Adapter, [hashtable]$Config = @{})
    $cfg = @{ TimeoutSec = 12; PollMs = 400; MaxPolls = 40; KillFile = ''; UseScrollLock = $true; ExpectedFirm = ''; AllowKeyboardFallback = $true }
    foreach ($k in $Config.Keys) { $cfg[$k] = $Config[$k] }
    return @{
        State = 'IDLE'; Adapter = $Adapter; Config = $cfg
        Results = New-Object System.Collections.Generic.List[object]
        Transitions = New-Object System.Collections.Generic.List[object]
        InputLog = New-Object System.Collections.Generic.List[object]
        MaskTerms = New-Object System.Collections.Generic.List[string]
        Lines = @{}; UsedKeyboard = $false; LastObservation = $null; Started = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
    }
}

function Set-WfState {
    param([hashtable]$Wf, [string]$To, [string]$Reason)
    if ($To -eq 'SAVED') { throw 'SAFETY: the SAVED state is not reachable in this version of VyaparSaleWorkflow.' }
    $from = $Wf.State
    if ($To -ne 'FAILED' -and $To -ne 'ABORTED') {
        $allowed = (Get-WfTransitions)[$from]
        if (-not ($allowed -contains $To)) { throw ('INVALID_TRANSITION ' + $from + ' -> ' + $To) }
    }
    elseif ($from -in @('FAILED', 'ABORTED', 'READY_FOR_APPROVAL', 'SAVED')) { return }
    $Wf.State = $To
    $Wf.Transitions.Add([pscustomobject]@{ Time = (Get-Date -Format 'HH:mm:ss.fff'); From = $from; To = $To; Reason = $Reason })
}

function New-OpResult {
    param([string]$Operation, [bool]$Success, [string]$Code, [string]$Field = '', [string]$Requested = '', [string]$Selected = '',
          [bool]$Verified = $false, [string]$Detail = '', [string]$Method = '', $Data = $null, [string]$State = '')
    return [pscustomobject]@{ operation = $Operation; success = $Success; code = $Code; field = $Field; requested = $Requested; selected = $Selected
        verified = $Verified; method = $Method; detail = $Detail; state = $State; data = $Data; time = (Get-Date -Format 'HH:mm:ss.fff') }
}

function Complete-Op {
    param([hashtable]$Wf, $Result, [string]$SuccessState)
    if ($Result.success) {
        if ($SuccessState -and $SuccessState -ne $Wf.State) { Set-WfState -Wf $Wf -To $SuccessState -Reason $Result.operation }
    }
    else {
        $to = 'FAILED'; if ($Result.code -eq 'KILL_SWITCH') { $to = 'ABORTED' }
        Set-WfState -Wf $Wf -To $to -Reason ($Result.operation + ': ' + $Result.code)
    }
    $Result.state = $Wf.State
    $Wf.Results.Add($Result)
    return $Result
}

function Test-WfCanRun {
    param([hashtable]$Wf, [string[]]$RequiredStates, [string]$Operation)
    if ($Wf.State -in @('FAILED', 'ABORTED')) { return (New-OpResult -Operation $Operation -Success $false -Code 'INVALID_STATE' -Detail ('workflow already ' + $Wf.State)) }
    if ($RequiredStates -and -not ($RequiredStates -contains $Wf.State)) { return (New-OpResult -Operation $Operation -Success $false -Code 'INVALID_STATE' -Detail ('state ' + $Wf.State + ' not in ' + ($RequiredStates -join ','))) }
    return $null
}
