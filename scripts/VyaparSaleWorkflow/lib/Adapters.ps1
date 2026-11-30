# Adapters.ps1 - the workflow talks to Vyapar only through an adapter:
#   live adapter : UIA observation + the gated input module (Input.ps1)
#   fake adapter : replays saved observations (offline tests); records every requested action, sends nothing

function New-LiveAdapter {
    param([switch]$NoVisual)
    $ctx = @{ Window = $null; ProcInfo = $null; NoVisual = [bool]$NoVisual }
    return @{
        Kind = 'live'; Ctx = $ctx; Calls = New-Object System.Collections.Generic.List[object]
        Observe   = { param($Wf, $Step) Get-LiveObservation -Ctx $Wf.Adapter.Ctx -Step $Step }
        InvokeEl  = { param($Wf, $Id, $Expect) $Wf.Adapter.Calls.Add("invoke $Id"); Invoke-WfElement -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id -ExpectedText $Expect }
        SetText   = { param($Wf, $Id, $Text) $Wf.Adapter.Calls.Add("settext $Id"); Set-WfValue -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id -Text $Text }
        TypeText  = { param($Wf, $Id, $Text, $ClearLen)
            $Wf.Adapter.Calls.Add("typetext $Id")
            Set-WfFocus -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id
            Start-Sleep -Milliseconds 300
            if ([int]$ClearLen -gt 0) { Send-WfKeys -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id -Keys '{END}'; Send-WfKeys -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id -Keys ('{BACKSPACE ' + [int]$ClearLen + '}') }
            Send-WfKeys -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id -Keys $Text -Literal }
        OpenSaleKey = { param($Wf) $Wf.Adapter.Calls.Add('key ALT+S'); Send-WfKeys -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId '' -Keys '%s' }
        FocusEl   = { param($Wf, $Id) Set-WfFocus -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id; Start-Sleep -Milliseconds 300 }
        KeyDown   = { param($Wf, $Id) $Wf.Adapter.Calls.Add("key DOWN $Id"); Send-WfKeys -Wf $Wf -Ctx $Wf.Adapter.Ctx -AutomationId $Id -Keys '{DOWN}'; Start-Sleep -Milliseconds 250 }
        EnterOn   = { param($Wf, $InputId, $RowId, $Expect) $Wf.Adapter.Calls.Add("enter $RowId"); Select-WfHighlightedSuggestion -Wf $Wf -Ctx $Wf.Adapter.Ctx -InputId $InputId -RowId $RowId -ExpectedText $Expect }
        Pause     = { param($Ms) Start-Sleep -Milliseconds $Ms }
    }
}

# Fake: Observations[0] is returned until the first action; every action advances one step.
# FailActions: names of actions that should throw (to test fallbacks / error paths).
function New-FakeAdapter {
    # AutoAdvance: observation indexes that are shown once and then replaced by the next one without any action
    # (simulates Vyapar changing on its own: transient re-render, asynchronous list filtering).
    param([object[]]$Observations, [string[]]$FailActions = @(), [int[]]$AutoAdvance = @())
    $state = @{ Ptr = 0; Obs = $Observations; Fail = $FailActions; Auto = $AutoAdvance }
    $advance = { param($Wf) if ($Wf.Adapter.State.Ptr -lt ($Wf.Adapter.State.Obs.Count - 1)) { $Wf.Adapter.State.Ptr++ } }
    return @{
        Kind = 'fake'; State = $state; Calls = New-Object System.Collections.Generic.List[object]; Advance = $advance
        Observe   = { param($Wf, $Step) $st = $Wf.Adapter.State; $o = $st.Obs[$st.Ptr]; if ($st.Auto -contains $st.Ptr -and $st.Ptr -lt ($st.Obs.Count - 1)) { $st.Ptr++ }; $o }
        InvokeEl  = { param($Wf, $Id, $Expect) $Wf.Adapter.Calls.Add("invoke $Id"); if ($Wf.Adapter.State.Fail -contains 'invoke') { throw 'ACTION_FAILED: fake invoke failure' }; Assert-InputAllowed -Wf $Wf -AutomationId $Id -Name $Expect -Purpose 'fake invoke' | Out-Null; & $Wf.Adapter.Advance $Wf }
        SetText   = { param($Wf, $Id, $Text) $Wf.Adapter.Calls.Add("settext $Id"); if ($Wf.Adapter.State.Fail -contains 'settext') { throw 'ACTION_FAILED: fake value failure' }; Assert-InputAllowed -Wf $Wf -AutomationId $Id -Name '' -Purpose 'fake set' | Out-Null; & $Wf.Adapter.Advance $Wf }
        TypeText  = { param($Wf, $Id, $Text, $ClearLen) $Wf.Adapter.Calls.Add("typetext $Id"); if ($Wf.Adapter.State.Fail -contains 'typetext') { throw 'FOCUS_MISMATCH: fake focus failure' }; Assert-InputAllowed -Wf $Wf -AutomationId $Id -Name '' -Purpose 'fake type' | Out-Null; $Wf.UsedKeyboard = $true; & $Wf.Adapter.Advance $Wf }
        OpenSaleKey = { param($Wf) $Wf.Adapter.Calls.Add('key ALT+S'); & $Wf.Adapter.Advance $Wf }
        FocusEl   = { param($Wf, $Id) Assert-InputAllowed -Wf $Wf -AutomationId $Id -Name '' -Purpose 'fake focus' | Out-Null }
        KeyDown   = { param($Wf, $Id) $Wf.Adapter.Calls.Add("key DOWN $Id"); $Wf.UsedKeyboard = $true; & $Wf.Adapter.Advance $Wf }
        EnterOn   = { param($Wf, $InputId, $RowId, $Expect) $Wf.Adapter.Calls.Add("enter $RowId"); if ($Wf.Adapter.State.Fail -contains 'enter') { throw 'ACTION_FAILED: fake enter failure' }; Assert-InputAllowed -Wf $Wf -AutomationId $RowId -Name $Expect -Purpose 'fake enter' | Out-Null; & $Wf.Adapter.Advance $Wf }
        Pause     = { param($Ms) }
    }
}
