#Requires -Version 7.0
[CmdletBinding()]
param([string]$Kompas = (Join-Path $env:ProgramFiles 'ASCON\KOMPAS-3D v24'))
$ErrorActionPreference = 'Stop'
$build = Join-Path $PSScriptRoot '..\build.ps1'
foreach ($config in 'Debug','Release') {
    & $build -Kompas $Kompas -Configuration $config
}
& $build -Kompas $Kompas -Configuration Release -Probe
foreach ($failure in 'Style','SecondLink','Exception') {
    & $build -Kompas $Kompas -Probe -Configuration Debug -InjectFailure $failure
}
