# Read-only scan for the morning-paper skill: open-point lists and local git state.
# Writes nothing, never fetches. Reads its settings from .morning-paper.json in the home folder;
# parameters override the file. -Max caps the entries printed per list.
param(
    [string[]]$Roots,
    [string[]]$Exclude,
    [string[]]$Lists,
    [string]$Marker,
    [string]$Settings = (Join-Path $HOME '.morning-paper.json'),
    [ValidateRange(1, 200)][int]$Max = 6,
    # News mode: also list the commits of the last N hours per repository (0 = off).
    [ValidateRange(0, 720)][int]$NewsHours = 0
)
$ErrorActionPreference = 'Continue'
$env:GIT_OPTIONAL_LOCKS = '0'
$env:GIT_NO_LAZY_FETCH = '1'
# Inherited variables would point git at another repository than the one named with -C.
foreach ($name in 'GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE') {
    Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
}
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

if (Test-Path -LiteralPath $Settings -PathType Leaf) {
    try { $config = Get-Content -LiteralPath $Settings -Raw -Encoding utf8 | ConvertFrom-Json -ErrorAction Stop }
    catch { "SETTINGS UNREADABLE: $Settings - $($_.Exception.Message)"; exit 2 }
    if (-not $Roots) { $Roots = @($config.roots) }
    if (-not $Exclude) { $Exclude = @($config.exclude) }
    if (-not $Lists) { $Lists = @($config.lists) }
    if (-not $Marker) { $Marker = [string]$config.marker }
}
$Roots = @($Roots | Where-Object { $_ })
$Lists = @($Lists | Where-Object { $_ })
if (-not $Roots.Count) { "NO SETTINGS: no project folders in $Settings and no -Roots given"; exit 2 }
if (-not $Lists.Count) { $Lists = @('TODO*.md') }
# GetFullPath turns forward slashes into the form FullName uses.
$excluded = @($Exclude | Where-Object { $_ } | ForEach-Object { [IO.Path]::GetFullPath($_).TrimEnd('\', '/') })

# .git is a folder in a main checkout and a file in a worktree or submodule.
function Test-GitFolder($path) { Test-Path -LiteralPath (Join-Path $path '.git') }
function Test-LinkedFolder($path) { Test-Path -LiteralPath (Join-Path $path '.git') -PathType Leaf }

$notes = @()
$folders = @(foreach ($root in $Roots) {
    $item = Get-Item -LiteralPath $root -ErrorAction SilentlyContinue
    if (-not $item) { $notes += "- $root : folder not found, not checked"; continue }
    if (Test-GitFolder $item.FullName) { $item; continue }
    Get-ChildItem -LiteralPath $item.FullName -Directory -ErrorAction SilentlyContinue
})
$folders = @($folders |
    Where-Object { $excluded -notcontains $_.FullName.TrimEnd('\', '/') } |
    Sort-Object FullName -Unique)

# A worktree whose main checkout is scanned anyway is covered there. One whose main checkout
# lies elsewhere stays in, once per repository.
$mains = @($folders | Where-Object { (Test-GitFolder $_.FullName) -and -not (Test-LinkedFolder $_.FullName) } |
    ForEach-Object { $_.FullName.TrimEnd('\', '/') })
$seen = @{}
$folders = @(foreach ($f in $folders) {
    if (Test-LinkedFolder $f.FullName) {
        $common = git -c safe.directory=* -C $f.FullName rev-parse --git-common-dir 2>$null
        if ($common) {
            $common = [IO.Path]::GetFullPath([IO.Path]::Combine($f.FullName, $common))
            if ($seen[$common] -or $mains -contains (Split-Path $common -Parent)) { continue }
            $seen[$common] = $true
        }
    }
    $f
})

'## Open-point lists'
$found = 0
foreach ($f in $folders) {
    $files = foreach ($dir in @($f.FullName, (Join-Path $f.FullName 'docs'), (Join-Path $f.FullName '.scratch'))) {
        foreach ($pattern in $Lists) {
            Get-ChildItem -LiteralPath $dir -File -Filter $pattern -ErrorAction SilentlyContinue
        }
    }
    foreach ($list in @($files | Sort-Object FullName -Unique)) {
        $found++
        try { $lines = @(Get-Content -LiteralPath $list.FullName -Encoding utf8 -ErrorAction Stop) }
        catch { $notes += "- $($list.FullName) : unreadable, not checked"; continue }
        # Examples inside fenced code blocks are not open points.
        $fenced = $false
        $lines = @(foreach ($line in $lines) {
            if ($line -match '^\s*(```|~~~)') { $fenced = -not $fenced }
            elseif (-not $fenced) { $line }
        })
        if (@($lines -match '^\s*([-*+]|\d+[.)])\s+\[[ xX]\]').Count) {
            $kind = 'open checkboxes'
            $entries = @($lines -match '^\s*([-*+]|\d+[.)])\s+\[ \]')
        } else {
            $kind = 'list lines'
            $entries = @($lines -match '^\s*([-*+]|\d+[.)])\s+\S')
        }
        $flagged = @()
        if ($Marker) { $flagged = @($entries | Where-Object { $_.Contains($Marker) }) }
        $count = "$($entries.Count) $kind"
        if ($Marker) { $count += ", $($flagged.Count) marked" }
        "### $($list.FullName) - $count, changed $($list.LastWriteTime.ToString('yyyy-MM-dd'))"
        # Marked entries first. Checkboxes then go by the latest date in the line; plain list
        # lines keep the file order, since their dates often belong to finished notes.
        if ($kind -eq 'list lines') {
            $plain = @($entries | Where-Object { -not ($Marker -and $_.Contains($Marker)) })
            $shown = @($flagged) + $plain | Select-Object -First $Max
        } else { $shown = $entries | Sort-Object -Descending -Property @(
            { [int]($Marker -and $_.Contains($Marker)) },
            {
                $m = [regex]::Matches($_, '20\d\d-\d\d-\d\d')
                if ($m.Count) { @($m | ForEach-Object Value | Sort-Object)[-1] } else { '' }
            },
            # Windows PowerShell does not keep equal entries in file order by itself.
            { -[array]::IndexOf($entries, $_) }
        ) | Select-Object -First $Max }
        foreach ($e in $shown) {
            $t = $e.Trim()
            if ($t.Length -gt 200) { $t = $t.Substring(0, 200) + ' ...' }
            "  $t"
        }
    }
}
"Lists found: $found (patterns: $($Lists -join ', '))"

''
'## Git (only what exists on this machine alone; against the last known remote state, no fetch)'
$checked = 0
foreach ($f in $folders) {
    if (-not (Test-GitFolder $f.FullName)) { continue }
    $checked++
    $path = $f.FullName
    # core.fsmonitor=false: a repository's config must not start a program during the scan.
    $dirty = @(git -c safe.directory=* -c core.fsmonitor=false -C $path status --porcelain 2>$null)
    if ($LASTEXITCODE -ne 0) { "- $path : git status FAILED, not checked"; continue }

    # Linked worktrees: their branch commits are counted below, their uncommitted files here.
    $porcelain = @(git -c safe.directory=* -C $path worktree list --porcelain 2>$null)
    if ($LASTEXITCODE -ne 0) { $notes += "- $path : worktrees not checked"; $porcelain = @() }
    $trees = $porcelain -match '^worktree ' -replace '^worktree ', ''
    foreach ($tree in @($trees)) {
        $tree = [IO.Path]::GetFullPath($tree).TrimEnd('\', '/')
        # Skip the folder itself, excluded folders and the git directory of a submodule.
        if ($tree -eq $path.TrimEnd('\', '/') -or $excluded -contains $tree -or $tree -match '[\\/]\.git([\\/]|$)') { continue }
        if (-not (Test-Path -LiteralPath $tree)) {
            $notes += "- $tree : worktree of $path is missing on disk, not checked"
            continue
        }
        $treeDirty = @(git -c safe.directory=* -c core.fsmonitor=false -C $tree status --porcelain 2>$null)
        if ($LASTEXITCODE -ne 0) { "- $tree : git status FAILED, not checked" }
        elseif ($treeDirty.Count) { "- $tree : worktree of $path, $($treeDirty.Count) uncommitted paths" }
    }

    # Stashes and detached HEADs are on no branch, so the branch count misses them.
    $extra = ''
    $stashes = @(git -c safe.directory=* -C $path stash list 2>$null).Count
    if ($LASTEXITCODE -ne 0) { $extra += ', stashes not checked' }
    elseif ($stashes) { $extra += ", $stashes stashes" }
    $head = $null
    $detached = @(foreach ($line in $porcelain) {
        if ($line -match '^HEAD ([0-9a-f]+)') { $head = $Matches[1] }
        elseif ($line -eq 'detached') { $head }
    })
    if ($detached.Count) {
        $loose = git -c safe.directory=* -C $path rev-list --count @detached --not --branches --remotes 2>$null
        if ($LASTEXITCODE -ne 0) { $extra += ', detached HEAD commits not checked' }
        elseif ([int]$loose -gt 0) { $extra += ", $loose commits only on a detached HEAD" }
    }

    $remotes = @(git -c safe.directory=* -C $path remote 2>$null)
    if ($LASTEXITCODE -ne 0) { "- $path : remotes FAILED, not checked"; continue }
    if ($remotes.Count -eq 0) {
        "- $path : no remote, $($dirty.Count) uncommitted paths$extra"
        continue
    }
    $unpushed = git -c safe.directory=* -C $path rev-list --count --branches --not --remotes 2>$null
    if ($LASTEXITCODE -ne 0) { "- $path : commit count FAILED, not checked"; continue }
    if ([int]$unpushed -gt 0 -or $dirty.Count -or $extra) {
        "- $path : $unpushed commits on no remote branch, $($dirty.Count) uncommitted paths$extra"
    }
}
if ($NewsHours -gt 0) {
    ''
    "## News: commits of the last $NewsHours hours (all local branches, merges left out, newest first, at most 40 per repository)"
    $newsRepos = 0
    foreach ($f in $folders) {
        if (-not (Test-GitFolder $f.FullName)) { continue }
        $log = @(git -c safe.directory=* -C $f.FullName log --all --no-merges --since="$NewsHours hours ago" --format='%h %ad %s' --date=format:'%m-%d %H:%M' 2>$null)
        if ($LASTEXITCODE -ne 0) { $notes += "- $($f.FullName) : news log FAILED, not checked"; continue }
        if (-not $log.Count) { continue }
        $newsRepos++
        "### $($f.FullName) - $($log.Count) commits"
        foreach ($l in ($log | Select-Object -First 40)) {
            $t = $l.Trim()
            if ($t.Length -gt 200) { $t = $t.Substring(0, 200) + ' ...' }
            "  $t"
        }
    }
    "News repos with commits: $newsRepos"
}
if ($notes.Count) {
    ''
    '## Not checked or skipped'
    $notes
}
"Repos checked: $checked"
