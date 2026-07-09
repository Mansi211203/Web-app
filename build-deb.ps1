# Build histoview .deb package using Docker (from Windows)
# Requires: Docker Desktop with WSL2 backend

$ErrorActionPreference = "Stop"
$Version = "1.0.0"

Write-Host "=== Building histoview_${Version}_amd64.deb via Docker ===" -ForegroundColor Cyan
Write-Host ""

# Build the Docker image
docker build -t histoview-builder -f Dockerfile.build .

if ($LASTEXITCODE -ne 0) {
    Write-Host "Build failed!" -ForegroundColor Red
    exit 1
}

# Extract the .deb from the image
if (-not (Test-Path -LiteralPath "dist")) {
    New-Item -ItemType Directory -Path "dist" | Out-Null
}

Write-Host "Extracting .deb from image..." -ForegroundColor Cyan
$container = docker create histoview-builder
docker cp "${container}:/histoview_${Version}_amd64.deb" "dist/histoview_${Version}_amd64.deb"
docker rm $container | Out-Null

Write-Host ""
Write-Host "=== Done ===" -ForegroundColor Green
Write-Host "Package: $((Get-Item -LiteralPath "dist/histoview_${Version}_amd64.deb").FullName)" -ForegroundColor Green
Write-Host "Size: $('{0:N1}' -f ((Get-Item -LiteralPath "dist/histoview_${Version}_amd64.deb").Length / 1MB)) MB" -ForegroundColor Green
Write-Host ""
Write-Host "Copy to Ubuntu and install:" -ForegroundColor Yellow
Write-Host "  sudo dpkg -i histoview_${Version}_amd64.deb" -ForegroundColor Yellow
Write-Host "  sudo apt-get install -f" -ForegroundColor Yellow
