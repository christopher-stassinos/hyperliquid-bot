$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = "C:\Users\XRIS\AppData\Local\Programs\Python\Python312\python.exe"

# Close previous project workers before relaunching.
$workers = @(Get-CimInstance Win32_Process | Where-Object {
  $_.Name -eq "python.exe" -and
  ($_.CommandLine -like "*alpaca_options_lab*collector.py*" -or
   $_.CommandLine -like "*alpaca_options_lab*dashboard.py*")
})
$parents = @($workers | Select-Object -ExpandProperty ParentProcessId -Unique)
$workers | ForEach-Object {
  Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 500
foreach ($parentId in $parents) {
  $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$parentId" -ErrorAction SilentlyContinue
  if ($parent -and $parent.Name -eq "powershell.exe" -and
      $parent.CommandLine -like "*alpaca_options_lab*") {
    Stop-Process -Id $parentId -Force -ErrorAction SilentlyContinue
  }
}

if ($env:ALPACA_API_KEY -and $env:ALPACA_SECRET_KEY) {
  Start-Process powershell -ArgumentList @(
    "-NoExit","-Command",
    "Set-Location -LiteralPath '$here'; `$host.UI.RawUI.WindowTitle='alpaca_options_lab - COLLECTOR'; & '$python' collector.py"
  )
}
Start-Process powershell -ArgumentList @(
  "-NoExit","-Command",
  "Set-Location -LiteralPath '$here'; `$host.UI.RawUI.WindowTitle='alpaca_options_lab - DASHBOARD'; & '$python' dashboard.py"
)
Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:5055"
