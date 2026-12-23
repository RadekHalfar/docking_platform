#!/usr/bin/env pwsh
# Build all Docker images for MCP Docking System
#
# Usage: .\docker_build.ps1 [options]
# Options:
#   -Services <service1,service2,...>  Build specific services only
#   -NoCache                           Build without using cache
#   -Parallel                          Build images in parallel (faster)
#   -Tag <tag>                         Image tag (default: latest); services build FROM the
#                                      base with the same tag, so another tag never replaces
#                                      the images a running stack uses
#   -Test                              After each image, its test image mcp-<image>-test:<tag>:
#                                      the image plus the test runner (docker/test.Dockerfile,
#                                      requirements/test.txt)
#
# Every build runs in this script's folder (the repository root), wherever it is started from.
# Exit 0 when every build succeeded, 1 otherwise, after the BUILD SUMMARY.
# ASCII only: Windows PowerShell 5.1 reads a script without a byte-order mark in the ANSI code page.

param(
    [string[]]$Services = @(),
    [string]$Tag = "latest",
    [switch]$NoCache,
    [switch]$Parallel,
    [switch]$Test
)

Write-Host ("=" * 80) -ForegroundColor Cyan
Write-Host "MCP Docking System - Docker Image Builder" -ForegroundColor Cyan
Write-Host ("=" * 80) -ForegroundColor Cyan
Write-Host ""

# Define all services and their build configurations
$allServices = @{
    "base" = @{
        dockerfile = "docker/base.Dockerfile"
        tag = "mcp-docking-base:$Tag"
        description = "Base image with Python and the shared core"
        # A test image runs as its runtime image does: the base as root (script-runner and
        # tools/mutate.sh install into it), the services as appuser.
        runAs = "root"
    }
    "rcsb-downloader" = @{
        dockerfile = "docker/rcsb_downloader.Dockerfile"
        tag = "mcp-rcsb-downloader:$Tag"
        description = "RCSB PDB structure downloader"
        depends = @("base")
        runAs = "appuser"
    }
    "ligand-preparer" = @{
        dockerfile = "docker/ligand_preparer.Dockerfile"
        tag = "mcp-ligand-preparer:$Tag"
        description = "Ligand preparation service"
        depends = @("base")
        runAs = "appuser"
    }
    "protein-preparer" = @{
        dockerfile = "docker/protein_preparer.Dockerfile"
        tag = "mcp-protein-preparer:$Tag"
        description = "Protein preparation service"
        depends = @("base")
        runAs = "appuser"
    }
    "moldina-runner" = @{
        dockerfile = "docker/moldina_runner.Dockerfile"
        tag = "mcp-moldina-runner:$Tag"
        description = "Moldina molecular docking service"
        depends = @("base")
        runAs = "appuser"
    }
    "ui" = @{
        dockerfile = "Dockerfile.ui"
        tag = "mcp-docking-ui:$Tag"
        description = "NiceGUI web UI"
        depends = @("base")
        runAs = "appuser"
    }
}

# Determine which services to build
# `-Services a,b` from a PowerShell prompt arrives as two strings, through `powershell -File` as
# one string "a,b": split both forms on commas.
$Services = @($Services | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($Services.Count -eq 0) {
    $servicesToBuild = $allServices.Keys | Sort-Object
} else {
    $servicesToBuild = $Services
}

# Validate service names
foreach ($service in $servicesToBuild) {
    if (-not $allServices.ContainsKey($service)) {
        Write-Host "Unknown service: $service" -ForegroundColor Red
        Write-Host "Available services: $($allServices.Keys -join ', ')" -ForegroundColor Yellow
        exit 1
    }
}

# Build base image first if any dependent services are being built
$needsBase = $false
foreach ($service in $servicesToBuild) {
    if ($allServices[$service].depends -contains "base") {
        $needsBase = $true
        break
    }
}

# The base goes first, once, whenever a service builds FROM it (named or not), as in the .sh.
if ($needsBase -or ($servicesToBuild -contains "base")) {
    $servicesToBuild = @("base") + @($servicesToBuild | Where-Object { $_ -ne "base" })
}

Write-Host "Building services: $($servicesToBuild -join ', ')" -ForegroundColor Green
Write-Host ""

# Build function
function Build-DockerImage {
    param(
        [string]$ServiceName,
        [hashtable]$Config,
        [bool]$UseCache,
        [string[]]$ExtraArgs = @()
    )
    
    Write-Host ("-" * 80) -ForegroundColor DarkGray
    Write-Host "Building: $ServiceName" -ForegroundColor Cyan
    Write-Host "   Description: $($Config.description)" -ForegroundColor Gray
    Write-Host "   Dockerfile: $($Config.dockerfile)" -ForegroundColor Gray
    Write-Host "   Tag: $($Config.tag)" -ForegroundColor Gray
    Write-Host ""
    
    $buildArgs = @(
        "build",
        "-f", $Config.dockerfile,
        "-t", $Config.tag,
        "--build-arg", "BASE_TAG=$Tag"
    ) + $ExtraArgs
    
    if (-not $UseCache) {
        $buildArgs += "--no-cache"
    }
    
    $buildArgs += "."
    
    $startTime = Get-Date
    
    try {
        # To the host, not the function's output: the caller reads only the boolean.
        & docker @buildArgs | Out-Host

        if ($LASTEXITCODE -eq 0) {
            $duration = (Get-Date) - $startTime
            Write-Host "Successfully built $ServiceName in $($duration.TotalSeconds.ToString('F1'))s" -ForegroundColor Green
            Write-Host ""
            return $true
        } else {
            Write-Host "FAILED to build $ServiceName" -ForegroundColor Red
            Write-Host ""
            return $false
        }
    } catch {
        Write-Host "ERROR building $ServiceName : $_" -ForegroundColor Red
        Write-Host ""
        return $false
    }
}

# The test image of a runtime image: docker/test.Dockerfile on top of it.
function Build-TestImage {
    param(
        [string]$ServiceName,
        [hashtable]$Config,
        [bool]$UseCache
    )
    $testConfig = @{
        dockerfile = "docker/test.Dockerfile"
        tag = $Config.tag -replace ':', '-test:'
        description = "$($Config.description), with the test runner"
    }
    return Build-DockerImage -ServiceName "$ServiceName-test" -Config $testConfig -UseCache $UseCache `
        -ExtraArgs @("--build-arg", "IMAGE=$($Config.tag)", "--build-arg", "RUN_AS=$($Config.runAs)")
}

# Build images
$successCount = 0
$failCount = 0
$totalStartTime = Get-Date
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Parallel -and $servicesToBuild.Count -gt 1) {
        Write-Host "Building images in parallel..." -ForegroundColor Yellow
        Write-Host ""
    
        # Build base first (if needed); every service builds FROM it, so none starts without it.
        $baseFailed = $false
        if ($servicesToBuild -contains "base") {
            $result = Build-DockerImage -ServiceName "base" -Config $allServices["base"] -UseCache (-not $NoCache)
            if ($result) { $successCount++ } else { $failCount++; $baseFailed = $true }
            $servicesToBuild = @($servicesToBuild | Where-Object { $_ -ne "base" })
        }
        if ($baseFailed) {
            Write-Host "Base failed: no service build started" -ForegroundColor Yellow
            $servicesToBuild = @()
        }

        # Build remaining services in parallel. Each job starts in this script's folder (Windows
        # PowerShell 5.1 starts a job in the user's Documents folder), prints docker's output and
        # ends with docker's exit code, which decides the job's result (its State is Completed
        # either way).
        $jobs = @()
        foreach ($service in $servicesToBuild) {
            $config = $allServices[$service]
            $jobs += Start-Job -Name $service -ScriptBlock {
                param($dir, $cfg, $cache, $baseTag)
                Set-Location -LiteralPath $dir
                $jobArgs = @("build", "-f", $cfg.dockerfile, "-t", $cfg.tag, "--build-arg", "BASE_TAG=$baseTag")
                if (-not $cache) { $jobArgs += "--no-cache" }
                $jobArgs += "."
                & docker @jobArgs 2>&1 | ForEach-Object { "$_" }
                $LASTEXITCODE
            } -ArgumentList $PSScriptRoot, $config, (-not $NoCache), $Tag
        }

        # Wait for all jobs
        foreach ($job in $jobs) {
            $output = @($job | Wait-Job | Receive-Job)
            $exitCode = if ($output.Count -gt 0) { $output[-1] } else { $null }
            if ($output.Count -gt 1) { $output[0..($output.Count - 2)] | Out-Host }
            if ($job.State -eq "Completed" -and $exitCode -eq 0) {
                Write-Host "Successfully built $($job.Name)" -ForegroundColor Green
                $successCount++
            } else {
                Write-Host "FAILED to build $($job.Name)" -ForegroundColor Red
                $failCount++
            }
        }

        $jobs | Remove-Job

        # Test images after the parallel builds, one at a time.
        if ($Test -and $failCount -eq 0) {
            foreach ($service in @("base") + $servicesToBuild) {
                if (Build-TestImage -ServiceName $service -Config $allServices[$service] -UseCache (-not $NoCache)) {
                    $successCount++
                } else {
                    $failCount++
                    break
                }
            }
        }
    } else {
        # Sequential build
        foreach ($service in $servicesToBuild) {
            $config = $allServices[$service]
            $result = Build-DockerImage -ServiceName $service -Config $config -UseCache (-not $NoCache)
        
            if ($result) {
                $successCount++
            } else {
                $failCount++
                Write-Host "Stopping build due to failure" -ForegroundColor Yellow
                break
            }
            if ($Test) {
                if (Build-TestImage -ServiceName $service -Config $config -UseCache (-not $NoCache)) {
                    $successCount++
                } else {
                    $failCount++
                    Write-Host "Stopping build due to failure" -ForegroundColor Yellow
                    break
                }
            }
        }
    }
} finally {
    Pop-Location
}

$totalDuration = (Get-Date) - $totalStartTime

Write-Host ("=" * 80) -ForegroundColor Cyan
Write-Host "BUILD SUMMARY" -ForegroundColor Cyan
Write-Host ("=" * 80) -ForegroundColor Cyan
Write-Host ""
Write-Host "Successful: $successCount" -ForegroundColor Green
Write-Host "Failed: $failCount" -ForegroundColor $(if ($failCount -gt 0) { "Red" } else { "Gray" })
Write-Host "Total time: $($totalDuration.TotalSeconds.ToString('F1'))s" -ForegroundColor Cyan
Write-Host ""

if ($failCount -eq 0) {
    Write-Host "All images built successfully!" -ForegroundColor Green
    Write-Host ""
    Write-Host "Next steps:" -ForegroundColor Cyan
    Write-Host "  1. View images: docker images --filter reference=mcp-*" -ForegroundColor White
    Write-Host "  2. Start services: docker compose up -d" -ForegroundColor White
    Write-Host "  3. Check status: docker compose ps" -ForegroundColor White
    Write-Host "  4. View logs: docker compose logs -f" -ForegroundColor White
} else {
    Write-Host "Build failed. Check errors above." -ForegroundColor Red
    exit 1
}
