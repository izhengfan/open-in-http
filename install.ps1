#Requires -Version 5.1
<#
    为当前用户添加 Open in http 的三个资源管理器右键菜单。

    用法：
        install.cmd
        install.cmd -PythonPath "C:\path\to\python.exe"
        install.cmd -DryRun

    只写入 HKCU（当前用户），不需要管理员权限。
#>
[CmdletBinding()]
param(
    [string]$PythonPath,
    [string]$MenuText = 'Open in http',
    [string]$SharedMenuText = 'open in http shared',
    [switch]$DryRun,
    [string]$UploadMenuText = 'Open in http shared + upload'
)

$ErrorActionPreference = 'Stop'
$IsZh = [System.Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName -eq 'zh'
$T = if ($IsZh) {
    @{
        MissingScript = '找不到 open_in_http.py：{0}'
        MissingPython = @"
未找到可用的 Python 3.7 及以上版本。
请先安装 Python：https://www.python.org/downloads/
或指定路径：install.cmd -PythonPath "C:\path\to\python.exe"
"@
        LabelPython   = 'Python: '
        LabelVersion  = '版本:   '
        LabelScript   = '脚本:   '
        DryRunHeader  = '[DryRun] 将写入以下注册表项：'
        DryRunMenu    = '    菜单: '
        DryRunCommand = '    命令: '
        DryRunNone    = '未做任何修改。'
        DoneTitle     = '安装完成。'
        DoneAdded     = '已添加右键菜单：“{0}”、“{1}”和“{2}”'
        DoneLocations = '可在以下位置使用：文件夹空白处、文件夹、驱动器、桌面空白处。'
        DoneShared    = '“open in http shared”监听 0.0.0.0，无登录验证，请仅在可信网络中使用。'
        DoneUpload    = '上传入口的口令显示在控制台。HTTP 明文传输口令和文件，请仅在可信网络临时使用。'
        DoneWin11     = 'Windows 11：若第一层菜单中看不到，请点“显示更多选项”或按 Shift+F10。'
        DoneUninstall = '卸载：运行 uninstall.cmd'
    }
}
else {
    @{
        MissingScript = 'Cannot find open_in_http.py: {0}'
        MissingPython = @"
No usable Python 3.7+ installation was found.
Install Python from https://www.python.org/downloads/
Or specify a path: install.cmd -PythonPath "C:\path\to\python.exe"
"@
        LabelPython   = 'Python:  '
        LabelVersion  = 'Version: '
        LabelScript   = 'Script:  '
        DryRunHeader  = '[DryRun] The following registry entries would be written:'
        DryRunMenu    = '    Menu:    '
        DryRunCommand = '    Command: '
        DryRunNone    = 'No changes were made.'
        DoneTitle     = 'Installation complete.'
        DoneAdded     = 'Added context menu entries: "{0}", "{1}", and "{2}"'
        DoneLocations = 'Available on: folder background, folders, drives, and desktop background.'
        DoneShared    = '"open in http shared" listens on 0.0.0.0 without authentication; use on trusted networks only.'
        DoneUpload    = 'The upload entry shows its token in the console. HTTP sends the token and files in plaintext. Use temporarily on trusted networks only.'
        DoneWin11     = 'Windows 11: if not shown in the top-level menu, click "Show more options" or press Shift+F10.'
        DoneUninstall = 'Uninstall: run uninstall.cmd'
    }
}

$ScriptDir = $PSScriptRoot
$ServerScript = Join-Path $ScriptDir 'open_in_http.py'
if (-not (Test-Path -LiteralPath $ServerScript -PathType Leaf)) {
    throw ($T.MissingScript -f $ServerScript)
}
$ServerScript = (Resolve-Path -LiteralPath $ServerScript).Path


function Test-PythonExe {
    param([string]$Exe)

    if ([string]::IsNullOrWhiteSpace($Exe)) { return $null }

    $item = Get-Item -LiteralPath $Exe -ErrorAction SilentlyContinue
    if (-not $item) { return $null }

    if ($item.PSIsContainer) {
        $Exe = Join-Path $item.FullName 'python.exe'
        if (-not (Test-Path -LiteralPath $Exe -PathType Leaf)) { return $null }
    }
    else {
        $Exe = $item.FullName
    }

    # 跳过 Microsoft Store 的 python.exe 占位程序
    if ($Exe -like '*\WindowsApps\python*.exe') { return $null }

    try {
        $output = & $Exe -c "import sys; assert sys.version_info >= (3, 7); print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $output) {
            $resolved = ($output | Select-Object -Last 1).Trim()
            if ($resolved -and (Test-Path -LiteralPath $resolved -PathType Leaf)) {
                return $resolved
            }
        }
    }
    catch {
        return $null
    }
    return $null
}


function Find-Python {
    $candidates = New-Object System.Collections.Generic.List[string]

    if ($PythonPath) { $candidates.Add($PythonPath) }

    foreach ($name in @('python.exe', 'python3.exe')) {
        Get-Command $name -All -ErrorAction SilentlyContinue | ForEach-Object {
            if ($_.Source) { $candidates.Add($_.Source) }
        }
    }

    $pyLauncher = Get-Command 'py.exe' -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $out = & $pyLauncher.Source -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) {
                $candidates.Add((($out | Select-Object -Last 1)).Trim())
            }
        }
        catch { }
    }

    # 官方安装器写入的注册表信息
    $pyRoots = @(
        'HKCU:\Software\Python\PythonCore',
        'HKLM:\Software\Python\PythonCore',
        'HKLM:\Software\WOW6432Node\Python\PythonCore'
    )
    foreach ($root in $pyRoots) {
        if (-not (Test-Path -Path $root)) { continue }
        foreach ($versionKey in (Get-ChildItem -Path $root -ErrorAction SilentlyContinue)) {
            $installKey = Join-Path $versionKey.PSPath 'InstallPath'
            if (-not (Test-Path -Path $installKey)) { continue }
            $props = Get-ItemProperty -LiteralPath $installKey -ErrorAction SilentlyContinue
            if (-not $props) { continue }
            if ($props.ExecutablePath) { $candidates.Add([string]$props.ExecutablePath) }
            if ($props.'(default)') { $candidates.Add([string]$props.'(default)') }
        }
    }

    # 常见安装目录
    $patterns = @()
    if ($env:LOCALAPPDATA) {
        $patterns += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python*\python.exe')
    }
    if ($env:ProgramFiles) {
        $patterns += (Join-Path $env:ProgramFiles 'Python*\python.exe')
    }
    foreach ($pattern in $patterns) {
        Get-Item -Path $pattern -ErrorAction SilentlyContinue | ForEach-Object {
            $candidates.Add($_.FullName)
        }
    }

    $seen = @{}
    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        $key = $candidate.ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $resolved = Test-PythonExe $candidate
        if ($resolved) { return $resolved }
    }

    return $null
}


$pythonExe = Find-Python
if (-not $pythonExe) {
    throw $T.MissingPython
}

$pythonVersion = (& $pythonExe --version 2>&1 | Out-String).Trim()
Write-Host "$($T.LabelPython)$pythonExe"
Write-Host "$($T.LabelVersion)$pythonVersion"
Write-Host "$($T.LabelScript)$ServerScript"
Write-Host ''

# "%V\." 里的 "\.", 是为了避免驱动器根目录（如 D:\）的结尾反斜杠
# 把命令行的结束引号转义掉。
$baseCommand = '"{0}" "{1}" "%V\."' -f $pythonExe, $ServerScript
$icon = '"{0}",0' -f $pythonExe

$verbEntries = @(
    @{
        Key = 'HKCU:\Software\Classes\Directory\shell\OpenInHttp'
        MenuText = $MenuText
        Command = $baseCommand
    },
    @{
        Key = 'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttp'
        MenuText = $MenuText
        Command = $baseCommand
    },
    @{
        Key = 'HKCU:\Software\Classes\Drive\shell\OpenInHttp'
        MenuText = $MenuText
        Command = $baseCommand
    },
    @{
        Key = 'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttp'
        MenuText = $MenuText
        Command = $baseCommand
    },
    @{
        Key = 'HKCU:\Software\Classes\Directory\shell\OpenInHttpShared'
        MenuText = $SharedMenuText
        Command = "$baseCommand --host 0.0.0.0"
    },
    @{
        Key = 'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttpShared'
        MenuText = $SharedMenuText
        Command = "$baseCommand --host 0.0.0.0"
    },
    @{
        Key = 'HKCU:\Software\Classes\Drive\shell\OpenInHttpShared'
        MenuText = $SharedMenuText
        Command = "$baseCommand --host 0.0.0.0"
    },
    @{
        Key = 'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttpShared'
        MenuText = $SharedMenuText
        Command = "$baseCommand --host 0.0.0.0"
    },
    @{
        Key = 'HKCU:\Software\Classes\Directory\shell\OpenInHttpSharedUpload'
        MenuText = $UploadMenuText
        Command = "$baseCommand --host 0.0.0.0 --upload"
    },
    @{
        Key = 'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttpSharedUpload'
        MenuText = $UploadMenuText
        Command = "$baseCommand --host 0.0.0.0 --upload"
    },
    @{
        Key = 'HKCU:\Software\Classes\Drive\shell\OpenInHttpSharedUpload'
        MenuText = $UploadMenuText
        Command = "$baseCommand --host 0.0.0.0 --upload"
    },
    @{
        Key = 'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttpSharedUpload'
        MenuText = $UploadMenuText
        Command = "$baseCommand --host 0.0.0.0 --upload"
    }
)

if ($DryRun) {
    Write-Host $T.DryRunHeader -ForegroundColor Yellow
    foreach ($entry in $verbEntries) {
        Write-Host "  $($entry.Key)"
        Write-Host "$($T.DryRunMenu)$($entry.MenuText)"
        Write-Host "$($T.DryRunCommand)$($entry.Command)"
    }
    Write-Host "  Icon: $icon"
    Write-Host ''
    Write-Host $T.DryRunNone -ForegroundColor Yellow
    return
}

foreach ($entry in $verbEntries) {
    $key = $entry.Key
    New-Item -Path $key -Force | Out-Null
    Set-Item -Path $key -Value $entry.MenuText
    New-ItemProperty -Path $key -Name 'Icon' -Value $icon -PropertyType String -Force | Out-Null
    New-ItemProperty -Path $key -Name 'NoWorkingDirectory' -Value ([string]::Empty) -PropertyType String -Force | Out-Null
    New-ItemProperty -Path $key -Name 'Position' -Value 'Top' -PropertyType String -Force | Out-Null

    New-Item -Path "$key\command" -Force | Out-Null
    Set-Item -Path "$key\command" -Value $entry.Command
}

Write-Host $T.DoneTitle -ForegroundColor Green
Write-Host ($T.DoneAdded -f $MenuText, $SharedMenuText, $UploadMenuText)
Write-Host $T.DoneLocations
Write-Host $T.DoneShared
Write-Host $T.DoneUpload
Write-Host $T.DoneWin11
Write-Host $T.DoneUninstall
