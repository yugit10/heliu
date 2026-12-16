param([Parameter(Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
function Invoke-CheckedGit {
    & git @args
    if ($LASTEXITCODE -ne 0) {throw "Git failed: $args"}
}
$tag = "v$Version"
$origin = Invoke-CheckedGit remote get-url origin
if ($origin -notmatch '^(https://github\.com/|git@github\.com:)yugit10/heliu(\.git)?$') { throw 'Unexpected repository' }
if ((Invoke-CheckedGit branch --show-current) -ne 'main') {throw 'Release from main'}
$visibility=gh repo view yugit10/heliu --json visibility --jq '.visibility'
if ($visibility -ne 'PUBLIC') {throw 'Public repository not verified'}
foreach ($file in 'Desktop.cs','quotas.py','static/app.js','CHANGELOG.md') {
    if (!(Select-String -SimpleMatch -LiteralPath $file -Pattern $Version -Quiet)){throw "Check version in $file"}
}
$paths=@(Invoke-CheckedGit diff --cached --name-only --diff-filter=ACMR)
foreach ($path in $paths) {
    if ($path -notmatch '^(\.gitignore|[\w.-]+\.(md|py|ps1|cs)|requirements\.txt|docs/workspace\.png|static/[\w.-]+\.(html|css|js|svg)|tests/(?:test_[\w]+|window_smoke)\.py)$') {
        throw "Review unexpected release file $path"
    }
}
git grep --cached -Il -E '(sk-[a-zA-Z0-9_-]{20,}|gh[pousr]_[a-zA-Z0-9]{20,}|github_pat_[a-zA-Z0-9_]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)' -- .
if ($LASTEXITCODE -ne 1) {throw 'Review possible credential or scan failure'}
Invoke-CheckedGit diff --cached --check
$dirty=@(Invoke-CheckedGit diff --name-only)
if ($dirty.Count) {throw 'Review unstaged changes before release'}
python -X utf8 -m unittest discover -s tests
if ($LASTEXITCODE) {throw 'Tests failed'}
foreach ($source in Get-ChildItem -LiteralPath static -Filter '*.js') {
    node --check $source.FullName
    if ($LASTEXITCODE) {throw 'UI syntax check failed'}
}
$existing=Invoke-CheckedGit tag --list $tag
if ($paths.Count) {
    if ($existing) {throw "Tag already exists: $tag"}
    Invoke-CheckedGit commit -m "Release $tag"
}
$head=Invoke-CheckedGit rev-parse HEAD
if (!$existing) {
    Invoke-CheckedGit tag -a $tag -m "Heliu $tag"
} elseif ((Invoke-CheckedGit rev-list -n 1 $tag) -ne $head) {
    throw 'Tag does not match HEAD'
}
Invoke-CheckedGit push --atomic -u origin main "refs/tags/$tag"
$refs=Invoke-CheckedGit ls-remote origin refs/heads/main "refs/tags/$tag^{}"
if (($refs -like "$head*").Count -ne 2) {throw 'Remote refs did not both match HEAD'}
$refs
