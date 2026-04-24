# create_zip.ps1
# Run this script to create the zip file for Amplify upload.
# Usage: cd amplify-deploy; .\create_zip.ps1

$ZipName = "sourcing-agent-ken-amplify.zip"
$PublicDir = ".\public"

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Sourcing Agent Ken — Amplify Package" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Remove old zip if exists
if (Test-Path $ZipName) {
    Remove-Item $ZipName -Force
    Write-Host "Removed old $ZipName" -ForegroundColor Yellow
}

# Create zip from public/ folder contents
Compress-Archive -Path "$PublicDir\*" -DestinationPath $ZipName -Force

$size = [math]::Round((Get-Item $ZipName).Length / 1KB, 1)
Write-Host "Created: $ZipName ($size KB)" -ForegroundColor Green
Write-Host ""
Write-Host "Next steps:" -ForegroundColor White
Write-Host "  1. Open: https://console.aws.amazon.com/amplify" -ForegroundColor Gray
Write-Host "  2. Click: New app -> Host web app" -ForegroundColor Gray
Write-Host "  3. Choose: Deploy without Git provider" -ForegroundColor Gray
Write-Host "  4. Upload: $ZipName" -ForegroundColor Gray
Write-Host "  5. Set env var API_URL = your FastAPI/Lambda URL" -ForegroundColor Gray
Write-Host ""
Write-Host "Done!" -ForegroundColor Green
