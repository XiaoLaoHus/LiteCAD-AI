# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT
[CmdletBinding()]
param(
    [string]$QtRoot = $env:QT_ROOT_DIR
)

$ErrorActionPreference = 'Stop'

try {
    if ([string]::IsNullOrWhiteSpace($QtRoot)) {
        throw "Qt root directory is not specified. Pass -QtRoot or set QT_ROOT_DIR to Qt 6.10.0 msvc2022_64 (for example C:\Qt\6.10.0\msvc2022_64)."
    }
    $QtRoot = [System.IO.Path]::GetFullPath($QtRoot.Trim())
    if (-not (Test-Path -LiteralPath $QtRoot -PathType Container)) {
        throw "Qt root directory does not exist: ${QtRoot} (expected Qt 6.10.0 msvc2022_64 directory)"
    }

    $DesktopDir = $PSScriptRoot
    if ([string]::IsNullOrWhiteSpace($DesktopDir)) {
        $DesktopDir = Split-Path -Parent $MyInvocation.MyCommand.Path
    }
    $ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $DesktopDir '..'))
    $SourceFile = Join-Path $DesktopDir 'LiteCadStyle.cpp'
    if (-not (Test-Path -LiteralPath $SourceFile -PathType Leaf)) {
        throw ('Theme plugin source file not found: ' + $SourceFile + ' (expected desktop/LiteCadStyle.cpp ending with #include "LiteCadStyle.moc" and its plugin json in the same directory)')
    }

    $MocExe = Join-Path $QtRoot 'bin\moc.exe'
    if (-not (Test-Path -LiteralPath $MocExe -PathType Leaf)) {
        throw "Qt moc.exe not found: ${MocExe}. Make sure QtRoot points to the Qt 6.10.0 msvc2022_64 directory."
    }

    $QtInclude = Join-Path $QtRoot 'include'
    $QtCoreInc = Join-Path $QtInclude 'QtCore'
    $QtGuiInc = Join-Path $QtInclude 'QtGui'
    $QtWidgetsInc = Join-Path $QtInclude 'QtWidgets'
    foreach ($inc in @($QtInclude, $QtCoreInc, $QtGuiInc, $QtWidgetsInc)) {
        if (-not (Test-Path -LiteralPath $inc -PathType Container)) {
            throw "Missing Qt include directory: ${inc} (requires QtCore, QtGui and QtWidgets headers)"
        }
    }

    $QtLibDir = Join-Path $QtRoot 'lib'
    foreach ($libName in @('Qt6Core.lib', 'Qt6Gui.lib', 'Qt6Widgets.lib')) {
        $libPath = Join-Path $QtLibDir $libName
        if (-not (Test-Path -LiteralPath $libPath -PathType Leaf)) {
            throw "Missing Qt library file: ${libPath} (requires ${libName} from msvc2022_64)"
        }
    }

    $clCmd = Get-Command cl.exe -ErrorAction SilentlyContinue
    if ($null -eq $clCmd) {
        throw "cl.exe was not found in PATH. Run this script in an MSVC x64 developer command prompt (VS 2022 x64 Native Tools Command Prompt or after vcvars64.bat)."
    }
    if ($env:VSCMD_ARG_TGT_ARCH -and $env:VSCMD_ARG_TGT_ARCH -ne 'x64') {
        throw "Current MSVC target architecture is $($env:VSCMD_ARG_TGT_ARCH); switch to an x64 environment (vcvars64.bat)."
    }

    $BuildDir = Join-Path $ProjectRoot 'local\desktop\build'
    $OutDir = Join-Path $ProjectRoot 'local\desktop\plugins\styles'
    $OutputDll = Join-Path $OutDir 'LiteCadStyle.dll'
    New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

    $MocFile = Join-Path $BuildDir 'LiteCadStyle.moc'
    $BuildDll = Join-Path $BuildDir 'LiteCadStyle.dll'
    $ObjFile = Join-Path $BuildDir 'LiteCadStyle.obj'
    $ImportLib = Join-Path $BuildDir 'LiteCadStyle.lib'

    $oldTemp = $env:TEMP
    $oldTmp = $env:TMP
    $env:TEMP = $BuildDir
    $env:TMP = $BuildDir
    Push-Location $BuildDir
    try {
        Write-Host "Running bin/moc.exe to generate LiteCadStyle.moc: ${MocExe}"
        $mocArgs = @($SourceFile, '-o', $MocFile, "-I$QtInclude", "-I$QtCoreInc", "-I$QtGuiInc", "-I$QtWidgetsInc")
        & $MocExe @mocArgs
        if ($LASTEXITCODE -ne 0) {
            throw "moc failed to generate LiteCadStyle.moc (exit code $LASTEXITCODE); check the source file and Qt 6.10.0 headers."
        }
        if (-not (Test-Path -LiteralPath $MocFile -PathType Leaf)) {
            throw "moc did not produce the expected file: ${MocFile}"
        }

        Write-Host "Running cl.exe to compile and link LiteCadStyle.dll ..."
        $clArgs = @(
            '/LD', '/std:c++17', '/EHsc', '/MD', '/utf-8', '/O2', '/permissive-', '/Zc:__cplusplus',
            '/DQT_NO_DEBUG', '/DNDEBUG',
            "/I$BuildDir", "/I$QtInclude", "/I$QtCoreInc", "/I$QtGuiInc", "/I$QtWidgetsInc",
            $SourceFile,
            "/Fo$ObjFile", "/Fe$BuildDll",
            '/link', "/IMPLIB:$ImportLib", "/LIBPATH:$QtLibDir",
            'Qt6Core.lib', 'Qt6Gui.lib', 'Qt6Widgets.lib'
        )
        & cl.exe @clArgs
        if ($LASTEXITCODE -ne 0) {
            throw "cl.exe compile/link failed (exit code $LASTEXITCODE); see the MSVC diagnostics above."
        }
        if (-not (Test-Path -LiteralPath $BuildDll -PathType Leaf) -or (Get-Item -LiteralPath $BuildDll).Length -le 0) {
            throw "Build did not produce a non-empty LiteCadStyle.dll: ${BuildDll}"
        }
    } finally {
        Pop-Location
        $env:TEMP = $oldTemp
        $env:TMP = $oldTmp
    }

    Copy-Item -LiteralPath $BuildDll -Destination $OutputDll -Force
    if (-not (Test-Path -LiteralPath $OutputDll -PathType Leaf) -or (Get-Item -LiteralPath $OutputDll).Length -le 0) {
        throw "Failed to copy the theme plugin to the output path: ${OutputDll}"
    }
    Write-Host "Build succeeded: ${OutputDll}"
    exit 0
} catch {
    [Console]::Error.WriteLine("Theme plugin build failed: " + $_.Exception.Message)
    exit 1
}
