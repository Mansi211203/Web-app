# Build the Linux binary using Docker (requires Docker Desktop on Windows)
# The resulting binary will be at dist/histoview/histoview

Write-Host "Building histoview Linux binary via Docker..." -ForegroundColor Cyan

docker build -t histoview-builder -f Dockerfile.build .

if ($LASTEXITCODE -ne 0) {
    Write-Host "Build failed!" -ForegroundColor Red
    exit 1
}

# Create a temporary container to copy the binary out
Write-Host "Extracting binary from container..." -ForegroundColor Cyan
$container = docker create histoview-builder
if (-not (Test-Path -LiteralPath "dist")) {
    New-Item -ItemType Directory -Path "dist" | Out-Null
}
docker cp ${container}:/usr/local/bin/histoview dist/histoview
docker rm ${container} | Out-Null

Write-Host "Binary created at: $((Get-Item -LiteralPath "dist/histoview").FullName)" -ForegroundColor Green
Write-Host "File size: $((Get-Item -LiteralPath "dist/histoview").Length / 1MB) MB" -ForegroundColor Green
