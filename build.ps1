#Requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet('Debug','Release')] [string]$Configuration = 'Release',
    [string]$Kompas = (Join-Path $env:ProgramFiles 'ASCON\KOMPAS-3D v24'),
    [switch]$TestsOnly,
    [switch]$Probe,
    [ValidateSet('None','Style','SecondLink','Exception')]
    [string]$InjectFailure = 'None'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if ($InjectFailure -ne 'None' -and $Configuration -ne 'Debug') {
    throw 'Fault injection is restricted to Debug.'
}
$destination = Join-Path $root "out\$Configuration"
if ($InjectFailure -ne 'None') { $destination = "$destination-$InjectFailure" }
if ($Probe) { $destination = "$destination-Probe" }
$objects = Join-Path $destination 'obj'
$package = Join-Path $destination 'KptProjection'
$headerDir = Join-Path $Kompas 'SDK\KsAPI\Include'
$vswhere = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
if (!(Test-Path -LiteralPath $vswhere)) { throw 'Visual Studio Installer with MSVC x64 is required.' }
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'MSVC x64 not found.' }
Import-Module (Join-Path $vs 'Common7\Tools\Microsoft.VisualStudio.DevShell.dll')
Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64 -no_logo'
$null = New-Item -ItemType Directory -Path $objects,$package -Force
$flags = @('/nologo','/std:c++20','/utf-8','/EHsc','/permissive-','/MD','/W4','/WX',
    '/Zc:__cplusplus','/DNOMINMAX','/DWIN32_LEAN_AND_MEAN','/DUNICODE','/D_UNICODE',
    '/D_ITERATOR_DEBUG_LEVEL=0',"/I$root\src")
if ($Configuration -eq 'Debug') {
    # The native SDK exchanges STL containers across the RTW boundary.
    $flags += @('/Od','/Z7','/DKPT_TRACE')
    if ($InjectFailure -ne 'None') {
        $fault = @{ Style=1; SecondLink=2; Exception=3 }[$InjectFailure]
        $flags += "/DKPT_TEST_FAILURE=$fault"
        Write-Warning "QA only. First pick will exercise $InjectFailure."
    }
} else {
    $flags += @('/O2','/DNDEBUG','/Gy','/Gw')
}
Push-Location -LiteralPath $objects
try {
    $test = Join-Path $destination 'ProjectionModeTests.exe'
    & cl.exe @flags "$root\tests\ProjectionModeTests.cpp" "/Fe:$test"
    if ($LASTEXITCODE) { throw 'Test compilation failed.' }
    & $test
    if ($LASTEXITCODE) { throw 'Core tests failed.' }
    $csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $cs = @('/nologo','/utf8output','/codepage:65001','/platform:x64','/warnaserror+','/optimize+')
    & $csc @cs /main:Kpt.SetupTests "/out:$destination\SetupTests.exe" "$root\tools\Setup.cs" "$root\tests\SetupTests.cs"
    if ($LASTEXITCODE) { throw 'Could not compile registration tests.' }
    & "$destination\SetupTests.exe"
    if ($LASTEXITCODE) { throw 'Registration tests failed.' }
    if ($TestsOnly) { return }
    if (!(Test-Path -LiteralPath "$headerDir\KsAPI.h")) { throw "SDK not found under $Kompas" }
    if ($Probe) {
        $driver = Join-Path $destination "KptProbe.rtw"
        & cl.exe @flags /MP4 /FC "/external:I$headerDir" /external:W0 /LD "$root\tests\kompas\Probe.cpp" "$root\src\Selection.cpp" "$root\src\Centers.cpp" /link /INCREMENTAL:NO "/OUT:$driver" "$Kompas\SDK\KsAPI\Lib64\ksAPI.lib"
        if ($LASTEXITCODE) { throw 'Probe compilation failed.' }
        $probeXml = [xml](Get-Content -LiteralPath "$root\tests\kompas\KptProbe.xml" -Raw -Encoding utf8)
        $probeXml.FirstChild.Encoding = 'utf-16'
        $probeXml.Save((Join-Path $destination 'KptProbe.xml'))
        Write-Output $driver
        return
    }
    $binary = Join-Path $package 'KptProjection.rtw'
    $sources = Get-ChildItem -LiteralPath "$root\src" -File -Filter '*.cpp' | Sort-Object Name | Select-Object -ExpandProperty FullName
    $link = @('/INCREMENTAL:NO','/OPT:REF','/OPT:ICF',"/OUT:$binary","/IMPLIB:$objects\KptProjection.lib")
    if ($Configuration -eq 'Debug') { $link += @('/DEBUG',"/PDB:$destination\KptProjection.pdb") }
    & rc.exe /nologo /i "$root\src" /fo Version.res "$root\resources\Version.rc"
    if ($LASTEXITCODE) { throw 'Version resource failed.' }
    & cl.exe @flags /MP4 "/external:I$headerDir" /external:W0 /LD $sources /link @link Version.res "$Kompas\SDK\KsAPI\Lib64\ksAPI.lib"
    if ($LASTEXITCODE) { throw 'RTW compilation failed.' }
    $exports = & dumpbin.exe /nologo /exports $binary
    foreach ($name in 'LoadKompasLibrary','UnloadKompasLibrary') {
        if (!($exports -match "\s$name\b")) {throw "Missing export $name"}
    }
    $xml = Get-Content -LiteralPath "$root\resources\KptProjection.xml" -Raw -Encoding utf8
    $manifest = [xml]$xml
    if ($manifest.application.libName -ne 'KptProjection') { throw 'Invalid library name.' }
    if ($manifest.SelectNodes('/application/appCommand').Count -ne 1 -or
        $manifest.SelectNodes('/application/toolBarSet[@id="REGIME_SKETCH_TOOLS"]/toolBar/appCommand[@id="1"]').Count -ne 1) {
        throw 'One sketch command is required.'
    }
    # v24 reads the native library manifest as UTF-16LE with BOM.
    $manifest.FirstChild.Encoding = 'utf-16'
    $manifest.Save((Join-Path $package 'KptProjection.xml'))
    Copy-Item -LiteralPath "$root\resources\KPTProjection-Mono.otf" -Destination $package -Force
    foreach ($name in 'KPTProjection-Base.otf','KPTProjection-Accent.otf') {
        Copy-Item -LiteralPath "$root\docs\ui-v2\$name" -Destination $package -Force
    }
    & python.exe -B -X utf8 "$root\resources\build_help.py" $package
    if ($LASTEXITCODE) { throw 'Could not build Russian help.' }
    $setup = Join-Path $destination 'KptSetup.exe'
    & $csc @cs "/out:$setup" "$root\tools\Setup.cs"
    if ($LASTEXITCODE) { throw 'Could not build setup.' }
    & $setup check
    if ($LASTEXITCODE) { throw 'Incomplete package.' }
    & python.exe -B -X utf8 "$root\tests\package.py" $package
    if ($LASTEXITCODE) { throw 'Package validation failed.' }
    Write-Output $binary
} finally {
    Pop-Location
}
