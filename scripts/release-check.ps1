[CmdletBinding()]
param(
    [switch]$AllowDirty,
    [switch]$SkipTests
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendRoot = Join-Path $projectRoot 'backend'
$frontendRoot = Join-Path $projectRoot 'frontend'
$python = Join-Path $backendRoot '.venv\Scripts\python.exe'
$temporaryEnvCreated = $false

function Write-Check {
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Output "[check] $Message"
}

function Invoke-NativeCheck {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    Write-Check $Name
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            throw "$Name failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }
}

function Test-RequiredFiles {
    $required = @(
        '.env.example',
        '.gitignore',
        'LICENSE',
        'README.md',
        'SECURITY.md',
        'CONTRIBUTING.md',
        'THIRD_PARTY_NOTICES.md',
        'compose.yaml',
        'backend\requirements.lock',
        'frontend\package-lock.json',
        '.github\workflows\ci.yml',
        '.github\dependabot.yml'
    )
    $missing = @(
        $required | Where-Object {
            -not (Test-Path -LiteralPath (Join-Path $projectRoot $_))
        }
    )
    if ($missing.Count -gt 0) {
        throw "Required release files are missing: $($missing -join ', ')"
    }
    Write-Check "Required release files: $($required.Count) present"
}

function Test-TrackedEnvironmentFiles {
    $tracked = @(git -C $projectRoot ls-files)
    if ($LASTEXITCODE -ne 0) {
        throw 'Unable to list tracked files.'
    }
    $unsafe = @(
        $tracked | Where-Object {
            $leaf = Split-Path $_ -Leaf
            $leaf -eq '.env' -or
                ($leaf -like '.env.*' -and $leaf -notlike '*.example')
        }
    )
    if ($unsafe.Count -gt 0) {
        throw "Tracked runtime environment files detected: $($unsafe -join ', ')"
    }
    Write-Check 'Tracked environment files: examples only'
}

function Test-RepositorySecrets {
    $patterns = @(
        @{
            Name = 'private-key'
            Regex = '-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'
        },
        @{
            Name = 'aws-access-key'
            Regex = '\bAKIA[0-9A-Z]{16}\b'
        },
        @{
            Name = 'alibaba-access-key'
            Regex = '\bLTAI[A-Za-z0-9]{12,}\b'
        },
        @{
            Name = 'provider-secret-key'
            Regex = '\bsk-[A-Za-z0-9_-]{20,}\b'
        },
        @{
            Name = 'jwt'
            Regex = '\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b'
        },
        @{
            Name = 'absolute-user-home'
            Regex = '(?i)[A-Z]:\\Users\\[^\\\s]+'
        }
    )
    $binaryExtensions = @(
        '.7z', '.docx', '.gif', '.gz', '.ico', '.jpeg', '.jpg', '.pdf',
        '.png', '.pyc', '.tar', '.webp', '.xlsx', '.zip'
    )
    $files = @(git -C $projectRoot ls-files --cached --others --exclude-standard)
    if ($LASTEXITCODE -ne 0) {
        throw 'Unable to enumerate repository files for secret scanning.'
    }
    $findings = [System.Collections.Generic.List[string]]::new()
    foreach ($relativePath in $files) {
        if ($binaryExtensions -contains [IO.Path]::GetExtension($relativePath).ToLowerInvariant()) {
            continue
        }
        $fullPath = Join-Path $projectRoot $relativePath
        if (-not (Test-Path -LiteralPath $fullPath -PathType Leaf)) {
            continue
        }
        try {
            $lines = [IO.File]::ReadAllLines($fullPath, [Text.Encoding]::UTF8)
        }
        catch {
            continue
        }
        for ($lineIndex = 0; $lineIndex -lt $lines.Count; $lineIndex++) {
            foreach ($pattern in $patterns) {
                if ([regex]::IsMatch($lines[$lineIndex], $pattern.Regex)) {
                    $findings.Add(
                        ('{0}:{1} [{2}]' -f $relativePath, ($lineIndex + 1), $pattern.Name)
                    )
                }
            }
        }
    }
    if ($findings.Count -gt 0) {
        throw "Potential secrets or private paths detected:`n$($findings -join "`n")"
    }
    Write-Check "Secret and private-path scan: $($files.Count) repository files clean"
}

function Test-MarkdownLinks {
    $markdownFiles = @(
        git -C $projectRoot ls-files --cached --others --exclude-standard '*.md' |
            Where-Object {
                Test-Path -LiteralPath (Join-Path $projectRoot $_)
            }
    )
    if ($LASTEXITCODE -ne 0) {
        throw 'Unable to enumerate Markdown files.'
    }
    $missing = [System.Collections.Generic.List[string]]::new()
    foreach ($relativePath in $markdownFiles) {
        $fullPath = Join-Path $projectRoot $relativePath
        $basePath = Split-Path -Parent $fullPath
        $content = Get-Content -LiteralPath $fullPath -Raw -Encoding utf8
        foreach ($match in [regex]::Matches($content, '\]\(([^)]+)\)')) {
            $target = $match.Groups[1].Value.Trim('<', '>')
            if ($target -match '^(?:https?://|mailto:|#)') {
                continue
            }
            $pathOnly = $target.Split('#')[0]
            if ([string]::IsNullOrWhiteSpace($pathOnly)) {
                continue
            }
            if (-not (Test-Path -LiteralPath (Join-Path $basePath $pathOnly))) {
                $missing.Add("$relativePath -> $target")
            }
        }
        $fenceCount = ([regex]::Matches($content, '(?m)^```')).Count
        if ($fenceCount % 2 -ne 0) {
            $missing.Add("$relativePath -> unbalanced code fences")
        }
    }
    if ($missing.Count -gt 0) {
        throw "Markdown validation failed:`n$($missing -join "`n")"
    }
    Write-Check "Markdown links and fences: $($markdownFiles.Count) files valid"
}

function Test-PowerShellSyntax {
    $scripts = @(Get-ChildItem -LiteralPath (Join-Path $projectRoot 'scripts') -Filter '*.ps1')
    $errors = [System.Collections.Generic.List[string]]::new()
    foreach ($script in $scripts) {
        $tokens = $null
        $parseErrors = $null
        [System.Management.Automation.Language.Parser]::ParseFile(
            $script.FullName,
            [ref]$tokens,
            [ref]$parseErrors
        ) | Out-Null
        foreach ($parseError in $parseErrors) {
            $errors.Add("$($script.Name):$($parseError.Extent.StartLineNumber) $($parseError.Message)")
        }
    }
    if ($errors.Count -gt 0) {
        throw "PowerShell syntax validation failed:`n$($errors -join "`n")"
    }
    Write-Check "PowerShell syntax: $($scripts.Count) scripts valid"
}

Push-Location $projectRoot
try {
    if (-not $AllowDirty) {
        $status = @(git status --porcelain)
        if ($LASTEXITCODE -ne 0) {
            throw 'Unable to inspect Git status.'
        }
        if ($status.Count -gt 0) {
            throw 'The worktree is dirty. Commit intended changes or pass -AllowDirty for local development.'
        }
    }

    Test-RequiredFiles
    Test-TrackedEnvironmentFiles
    Test-RepositorySecrets
    Test-MarkdownLinks
    Test-PowerShellSyntax

    if (-not (Test-Path -LiteralPath $python)) {
        throw "Backend virtual environment not found: $python"
    }

    Invoke-NativeCheck `
        -Name 'Python dependency consistency' `
        -FilePath $python `
        -ArgumentList @('-m', 'pip', 'check') `
        -WorkingDirectory $backendRoot

    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.env'))) {
        Copy-Item `
            -LiteralPath (Join-Path $projectRoot '.env.example') `
            -Destination (Join-Path $projectRoot '.env')
        $temporaryEnvCreated = $true
    }
    Invoke-NativeCheck `
        -Name 'Docker Compose configuration' `
        -FilePath 'docker' `
        -ArgumentList @('compose', 'config', '--quiet') `
        -WorkingDirectory $projectRoot

    if (-not $SkipTests) {
        Invoke-NativeCheck `
            -Name 'Backend tests' `
            -FilePath $python `
            -ArgumentList @('-m', 'pytest') `
            -WorkingDirectory $backendRoot
        Invoke-NativeCheck `
            -Name 'Ruff' `
            -FilePath $python `
            -ArgumentList @('-m', 'ruff', 'check', '.') `
            -WorkingDirectory $backendRoot
        Invoke-NativeCheck `
            -Name 'mypy' `
            -FilePath $python `
            -ArgumentList @('-m', 'mypy', 'app') `
            -WorkingDirectory $backendRoot

        $npm = (Get-Command npm.cmd -ErrorAction Stop).Source
        Invoke-NativeCheck `
            -Name 'Frontend type check' `
            -FilePath $npm `
            -ArgumentList @('run', 'type-check') `
            -WorkingDirectory $frontendRoot
        Invoke-NativeCheck `
            -Name 'Frontend tests' `
            -FilePath $npm `
            -ArgumentList @('test') `
            -WorkingDirectory $frontendRoot
        Invoke-NativeCheck `
            -Name 'Frontend production build' `
            -FilePath $npm `
            -ArgumentList @('run', 'build') `
            -WorkingDirectory $frontendRoot
    }

    Write-Output '[pass] Release preflight completed without external model calls.'
}
finally {
    if ($temporaryEnvCreated -and (Test-Path -LiteralPath (Join-Path $projectRoot '.env'))) {
        Remove-Item -LiteralPath (Join-Path $projectRoot '.env')
    }
    Pop-Location
}
