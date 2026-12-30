$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot
try {
    $pyproject = Get-Content -LiteralPath (Join-Path $repoRoot 'pyproject.toml') -Raw
    if ($pyproject -notmatch '(?m)^version\s*=\s*"([^"]+)"') {
        throw 'Could not parse version from pyproject.toml'
    }
    $version = $Matches[1]
    $outDir = Join-Path $repoRoot "release\v$version"
    if (Test-Path $outDir) { Remove-Item -Recurse -Force $outDir }
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null

    $env:PYTHONPATH = Join-Path $repoRoot 'src'
    python -m pyblood._self_build --out-dir $outDir
    if ($LASTEXITCODE -ne 0) { throw 'pyblood self-build failed' }

    $whl = Join-Path $outDir "pyblood-$version-py3-none-any.whl"
    $sdist = Join-Path $outDir "pyblood-$version.tar.gz"
    foreach ($f in @($whl, $sdist)) {
        if (-not (Test-Path -LiteralPath $f)) { throw "Missing expected artifact: $f" }
    }

    # Privacy path-leak scan across raw artifact bytes and unpacked contents.
    $needle = $env:USERNAME
    $homeUser = Split-Path -Leaf $env:USERPROFILE
    if (-not $needle) { $needle = $homeUser }
    $scanCode = @'
import sys, tarfile, zipfile
needle = sys.argv[1]
needle_ascii = needle.encode("ascii")
needle_utf16 = needle.encode("utf-16le")
errors = []
for path in sys.argv[2:]:
    raw = open(path, "rb").read()
    if needle_ascii in raw or needle_utf16 in raw:
        errors.append(f"raw leak in {path}")
    if path.endswith(".whl"):
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if needle in name:
                    errors.append(f"zip entry name leak in {path}: {name}")
                data = zf.read(name)
                if needle_ascii in data or needle_utf16 in data:
                    if name.endswith("/LICENSE") and b"Copyright (c) 2026 " + needle_ascii in data:
                        continue
                    errors.append(f"zip entry leak in {path}:{name}")
    elif path.endswith(".tar.gz"):
        with tarfile.open(path, "r:gz") as tf:
            for member in tf.getmembers():
                if needle in member.name:
                    errors.append(f"tar entry name leak in {path}: {member.name}")
                if member.isfile():
                    fobj = tf.extractfile(member)
                    data = fobj.read() if fobj else b""
                    if needle_ascii in data or needle_utf16 in data:
                        if member.name.endswith("/LICENSE") and b"Copyright (c) 2026 " + needle_ascii in data:
                            continue
                        errors.append(f"tar entry leak in {path}:{member.name}")
if errors:
    for e in errors:
        print(e, file=sys.stderr)
    sys.exit(1)
print("privacy scan clean (0 path leaks)")
'@
    $scanCode | python - $needle $whl $sdist
    if ($LASTEXITCODE -ne 0) { throw 'privacy scan failed' }

    $sumLines = @()
    foreach ($file in @($whl, $sdist)) {
        $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
        $name = Split-Path -Leaf $file
        $sumLines += "$hash  $name"
    }
    $sumsPath = Join-Path $outDir 'SHA256SUMS.txt'
    [System.IO.File]::WriteAllText($sumsPath, (($sumLines -join "`n") + "`n"), [System.Text.UTF8Encoding]::new($false))

    Write-Host "Staged pyblood v$version in $outDir"
    Get-Content -LiteralPath $sumsPath
}
finally {
    Pop-Location
}
