# Inspect visible Nest controls only. No navigation, clicks or network calls.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$windows = @(Get-Process -Name DLsiteNest -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero })
if (!$windows.Count) {
    Write-Output 'Nest の画面を取得できません。ゲームの更新項目を表示してから再実行してください。'
    return
}
$count = 0
foreach ($process in $windows) {
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($process.MainWindowHandle)
    $controls = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($control in $controls) {
        try {
            $info = $control.Current
            if ($info.IsOffscreen -or $info.Name -notmatch '^(アップデート|更新|バージョンアップ|Update)(する|をする|あり|可能|があります|を確認)?$') { continue }
            $count++
            [PSCustomObject]@{
                Label = $info.Name
                Type = $info.ControlType.ProgrammaticName
                Enabled = $info.IsEnabled
                SupportsInvoke = $control.GetCurrentPropertyValue(
                    [System.Windows.Automation.AutomationElement]::IsInvokePatternAvailableProperty)
            } | Format-List
        } catch [System.Windows.Automation.ElementNotAvailableException] { continue }
    }
}
Write-Output "更新に関連する表示候補 $count 件（作品か本体かは未判定）。操作は行っていません。"
