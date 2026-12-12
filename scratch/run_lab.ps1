# Chạy lại toàn bộ chuỗi lệnh CP0 -> CP5 + bonus B2 và lưu log bằng chứng vào submission/evidence/.
# Chạy từ bất kỳ đâu:   powershell -ExecutionPolicy Bypass -File scratch\run_lab.ps1 [-Reset]
#   -Reset : xóa registry/audit/report/hotfix/log do CLI sinh ra để chạy lại từ đầu (ví dụ sau khi điền key Langfuse).
# Không sửa tay file JSON nào: mọi file trong release/ và submission/reports/ đều do CLI sinh ra.
param([switch]$Reset)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
Set-Location (Split-Path $PSScriptRoot -Parent)

$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
$ev = "submission\evidence"
$rp = "submission\reports"
$incident = "INC-2607"

function Invoke-Lab {
    param([string]$Log, [string[]]$CliArgs, [string]$Script = "src/run.py")
    $shown = "python $Script " + (($CliArgs | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' ')
    Write-Host "`n>>> $shown" -ForegroundColor Cyan
    $start = Get-Date
    $out = & $py $Script @CliArgs 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    $secs = ((Get-Date) - $start).TotalSeconds
    $out | ForEach-Object { Write-Host $_ }
    Write-Host "(exit code $code, $([math]::Round($secs, 2)) s)" -ForegroundColor DarkGray
    if ($Log) {
        $text = @("$ $shown") + $out + @("", "(exit code $code, $([math]::Round($secs, 2)) s)", "")
        $text | Out-File -FilePath (Join-Path $ev $Log) -Encoding utf8 -Append
    }
    return $code
}

if ($Reset) {
    Write-Host "Reset: xóa các file do CLI sinh ra" -ForegroundColor Yellow
    Remove-Item -Force -ErrorAction SilentlyContinue release\registry.json, release\audit_log.jsonl, release\bundles\v3-hotfix.yaml
    Get-ChildItem $rp -Filter *.json -ErrorAction SilentlyContinue | Remove-Item -Force
}
# Log do script này sinh ra luôn ghi mới (giữ nguyên log CP1 cp1-*.txt và ảnh chụp).
Get-ChildItem $ev -Filter *.txt -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^(cp0|cp2|cp3|cp4|cp5|b2|final)-' } | Remove-Item -Force

# ---------------- CP0 ----------------
Invoke-Lab "cp0-status.txt" @("status") | Out-Null

# ---------------- CP2 ----------------
Invoke-Lab "cp2-init-eval-v1.txt" @("init") | Out-Null
Invoke-Lab "cp2-init-eval-v1.txt" @("status") | Out-Null
Invoke-Lab "cp2-init-eval-v1.txt" @("eval", "--label", "production") | Out-Null

# Thử sửa v1.yaml SAU khi đăng ký (đổi temperature 0.2 -> 0.25), chạy eval, rồi khôi phục đúng từng byte.
$v1 = "release\bundles\v1.yaml"
$orig = [IO.File]::ReadAllBytes((Resolve-Path $v1))
try {
    $txt = [Text.Encoding]::UTF8.GetString($orig).Replace("temperature: 0.2", "temperature: 0.25")
    [IO.File]::WriteAllBytes((Resolve-Path $v1), [Text.Encoding]::UTF8.GetBytes($txt))
    "# Thử sửa release/bundles/v1.yaml sau khi đăng ký: temperature 0.2 -> 0.25" | Out-File (Join-Path $ev "cp2-immutability.txt") -Encoding utf8
    Invoke-Lab "cp2-immutability.txt" @("eval", "--label", "production", "--no-trace") | Out-Null
} finally {
    [IO.File]::WriteAllBytes((Resolve-Path $v1), $orig)
    "# Đã hoàn tác v1.yaml (khôi phục nguyên bản), chạy lại status:" | Out-File (Join-Path $ev "cp2-immutability.txt") -Encoding utf8 -Append
    Invoke-Lab "cp2-immutability.txt" @("status") | Out-Null
}

# ---------------- CP3 ----------------
$base = Get-ChildItem $rp -Filter "eval-v1-*.json" | Where-Object { $_.Name -notmatch "limit|temp" } | Select-Object -First 1
Invoke-Lab "cp3-gate-inconclusive.txt" @("eval", "--bundle", "release/bundles/v1.yaml", "--limit", "10", "--out", "$rp/eval-v1-limit10.json") | Out-Null
Invoke-Lab "cp3-gate-inconclusive.txt" @("gate", "--baseline", "$rp/$($base.Name)", "--candidate", "$rp/eval-v1-limit10.json", "--out", "$rp/gate-cp3-inconclusive.json") | Out-Null

foreach ($t in @("07", "04")) {
    $log = if ($t -eq "07") { "cp3-gate-scratch.txt" } else { "cp3-gate-scratch-temp04.txt" }
    Invoke-Lab $log @("diff", "--a", "release/bundles/v1.yaml", "--b", "scratch/v1-temp$t.yaml") | Out-Null
    Invoke-Lab $log @("eval", "--bundle", "scratch/v1-temp$t.yaml") | Out-Null
    $cand = Get-ChildItem $rp -Filter "eval-v1-temp$t-*.json" | Select-Object -First 1
    Invoke-Lab $log @("gate", "--baseline", "$rp/$($base.Name)", "--candidate", "$rp/$($cand.Name)", "--out", "$rp/gate-cp3-temp$t.json") | Out-Null
}

# ---------------- CP4 ----------------
Invoke-Lab "cp4-ci-v2.txt" @("ci", "--candidate", "release/bundles/v2.yaml") | Out-Null
Invoke-Lab "cp4-release-paused.txt" @("release", "--candidate", "release/bundles/v2.yaml", "--judge-timeout", "0.3") | Out-Null
Invoke-Lab "cp4-release-promoted.txt" @("release", "--candidate", "release/bundles/v2.yaml") | Out-Null
Invoke-Lab "cp4-release-promoted.txt" @("status") | Out-Null
Invoke-Lab "cp4-eval-v2-production.txt" @("eval", "--label", "production") | Out-Null

# ---------------- CP5 ----------------
Invoke-Lab "cp5-make-fault-diff.txt" @("make-fault") | Out-Null
Invoke-Lab "cp5-make-fault-diff.txt" @("diff", "--a", "release/bundles/v2.yaml", "--b", "release/bundles/v3-hotfix.yaml") | Out-Null
Invoke-Lab "cp5-ci-v3-hotfix.txt" @("ci", "--candidate", "release/bundles/v3-hotfix.yaml") | Out-Null
Invoke-Lab "cp5-release-blocked.txt" @("release", "--candidate", "release/bundles/v3-hotfix.yaml") | Out-Null
Invoke-Lab "cp5-release-override.txt" @("release", "--candidate", "release/bundles/v3-hotfix.yaml",
    "--override", "emergency-promotion-v1",
    "--reason", "Sales yêu cầu lên ngay trong tối nay dù gate FAIL (cost/latency); chấp nhận rủi ro tạm thời, theo dõi production",
    "--ticket", $incident) | Out-Null
Invoke-Lab "cp5-eval-production-after-override.txt" @("eval", "--label", "production") | Out-Null

$reg = Get-Content release\registry.json -Raw -Encoding UTF8 | ConvertFrom-Json
$v2ver = ($reg.versions | Where-Object { $_.bundle_path -eq "release/bundles/v2.yaml" }).version
Invoke-Lab "cp5-rollback.txt" @("rollback", "--to-version", "$v2ver",
    "--reason", "Hotfix v3 (model logix-pro) làm cost/item và p95 latency vượt policy; quay về v2 đã qua gate",
    "--ticket", $incident) | Out-Null
Invoke-Lab "cp5-rollback.txt" @("status") | Out-Null

# ---------------- B2 ----------------
Invoke-Lab "b2-drift.txt" @("drift") | Out-Null
Invoke-Lab "b2-drift.txt" @("eval", "--label", "production", "--dataset", "peak", "--out", "$rp/eval-v2-peak.json") | Out-Null

# ---------------- Test ----------------
Write-Host "`n>>> pytest -q" -ForegroundColor Cyan
$t = & $py -m pytest -q 2>&1 | ForEach-Object { "$_" }
$t | ForEach-Object { Write-Host $_ }
(@("$ pytest -q") + $t) | Out-File (Join-Path $ev "final-pytest.txt") -Encoding utf8
