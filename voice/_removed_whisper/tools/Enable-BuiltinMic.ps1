# Enables ONE disabled audio capture endpoint (the built-in "Microphone / Realtek(R) Audio") through the same
# Windows audio policy interface the Sound control panel uses. Changes nothing else. Usage:
#   powershell -ExecutionPolicy Bypass -File Enable-BuiltinMic.ps1 [-EndpointGuid {...}]
param([string]$EndpointGuid = '{ddbc73f3-69e8-401a-8093-c21fdaf61806}')
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[Guid("f8679f50-850a-41cf-9c72-430f290290c8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPolicyConfig {
    int GetMixFormat(); int GetDeviceFormat(); int ResetDeviceFormat(); int SetDeviceFormat();
    int GetProcessingPeriod(); int SetProcessingPeriod(); int GetShareMode(); int SetShareMode();
    int GetPropertyValue(); int SetPropertyValue(); int SetDefaultEndpoint();
    [PreserveSig] int SetEndpointVisibility([MarshalAs(UnmanagedType.LPWStr)] string deviceId, [MarshalAs(UnmanagedType.Bool)] bool visible);
}
[ComImport, Guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")] class PolicyConfigClient {}
public static class MicPolicy {
    public static int Show(string id) { var pc = (IPolicyConfig)new PolicyConfigClient(); return pc.SetEndpointVisibility(id, true); }
}
'@
$id = '{0.0.1.00000000}.' + $EndpointGuid
$hr = [MicPolicy]::Show($id)
$state = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture\$EndpointGuid").DeviceState
'SetEndpointVisibility hr=0x{0:X}  DeviceState now=0x{1:X}' -f $hr, $state
