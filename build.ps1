$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
python assets.py
if ($LASTEXITCODE) {throw "Cannot prepare offline display assets"}
$dest = Join-Path $PSScriptRoot 'desktop-app'
New-Item -ItemType Directory -Force -Path $dest,'.local' | Out-Null
$version = '1.0.4402.50'
if (!(Test-Path '.local\webview\lib\net462\Microsoft.Web.WebView2.Core.dll')) {
    Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile .local\webview.zip
    Expand-Archive .local\webview.zip -DestinationPath .local\webview -Force
}
Copy-Item .local\webview\lib\net462\Microsoft.Web.WebView2.Core.dll,.local\webview\runtimes\win-x64\native\WebView2Loader.dll -Destination $dest
Copy-Item .local\webview\LICENSE.txt "$dest\WebView2-LICENSE.txt"
Copy-Item .local\webview\NOTICE.txt "$dest\WebView2-NOTICE.txt"
Add-Type -AssemblyName System.Drawing
$bitmap = [Drawing.Bitmap]::new(64,64)
$draw = [Drawing.Graphics]::FromImage($bitmap)
$draw.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
$brush=[Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#5b4be8'))
$draw.FillRectangle($brush,13,1,38,62)
$draw.FillRectangle($brush,1,13,62,38)
foreach ($x in 1,39){foreach($y in 1,39){$draw.FillEllipse($brush,$x,$y,24,24)}}
$pen=[Drawing.Pen]::new([Drawing.Color]::White,6)
$pen.StartCap=$pen.EndCap=[Drawing.Drawing2D.LineCap]::Round
$draw.DrawBezier($pen,14,21,36,21,28,43,50,43)
$draw.DrawBezier($pen,14,43,36,43,28,21,50,21)
$draw.FillEllipse([Drawing.Brushes]::Aquamarine,41,15,12,12)
$stream=[IO.File]::Create((Join-Path $PSScriptRoot '.local\icon.ico'))
[Drawing.Icon]::FromHandle($bitmap.GetHicon()).Save($stream)
$stream.Close()
$draw.Dispose()
$bitmap.Dispose()
$compiler = "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $compiler /nologo /target:exe /platform:x64 /codepage:65001 "/out:$dest\Runner.exe" Runner.cs
if ($LASTEXITCODE) {throw "Isolated runner build failed"}
& $compiler /nologo /target:winexe /platform:x64 /codepage:65001 /win32icon:.local\icon.ico "/out:$dest\合流.exe" "/reference:$dest\Microsoft.Web.WebView2.Core.dll" Desktop.cs
if ($LASTEXITCODE) {throw "Windows build failed"}
if (!(Test-Path .local\embed.zip)){
    Invoke-WebRequest 'https://www.python.org/ftp/python/3.13.5/python-3.13.5-embed-amd64.zip' -OutFile .local\embed.zip
}
if ((Get-FileHash .local\embed.zip).Hash -ne '7D2650FD9D1B9D002D4A315D5F354247FD6A44F30517C7EF577B08F57A0FB6D9'){throw "Embedded Python checksum mismatch"}
$runtime=Join-Path $dest 'runtime'
Expand-Archive .local\embed.zip -DestinationPath $runtime -Force
Add-Content "$runtime\python313._pth" '..\..' -Encoding ascii
$site=python -c "import sysconfig;print(sysconfig.get_path('purelib'))"
foreach ($pkg in 'flask','werkzeug','jinja2','markupsafe','blinker','click','itsdangerous','colorama'){
    Copy-Item -LiteralPath "$site\$pkg" -Destination $runtime -Recurse -Force
    Copy-Item "$site\$pkg-*.dist-info" -Destination $runtime -Recurse -Force
}
& "$runtime\python.exe" -X utf8 -c "import app, providers; print('Backend ready:', list(providers.catalog()))"
if ($LASTEXITCODE) {throw "Backend build failed"}
Get-Item "$dest\合流.exe","$runtime\python.exe" | Select-Object FullName,Length
