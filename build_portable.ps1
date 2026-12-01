$ErrorActionPreference = "Stop"
$DistDir = "dist_portable"
$PyDir = "$DistDir\python_portable"

if (Test-Path $DistDir) { Remove-Item $DistDir -Recurse -Force }
New-Item -ItemType Directory -Path $PyDir -Force | Out-Null

Write-Host "1. Windows Python Embeddable (64-bit) Python ile indiriliyor ve aciliyor..."
python -c "import urllib.request, zipfile, os; u='https://'+'www.python.org/ftp/python/3.12.8/'+'python-3.12.8-embed-amd64.zip'; urllib.request.urlretrieve(u, 'py_embed.zip'); zipfile.ZipFile('py_embed.zip').extractall(r'$PyDir'); os.remove('py_embed.zip'); print('Python Embeddable basariyla acildi!')"

Write-Host "2. Portable Python yolu yapilandiriliyor..."
$PthFile = Get-ChildItem -Path $PyDir -Filter "python*._pth" | Select-Object -First 1
$PthContent = Get-Content $PthFile.FullName
$PthContent = $PthContent -replace "#import site", "import site"
$PthContent += "`r`n.."
Set-Content -Path $PthFile.FullName -Value $PthContent

Write-Host "3. Kutuphaneler (ezdxf, numpy) paketleniyor..."
python -m pip install --upgrade --target="$PyDir\Lib\site-packages" ezdxf numpy

Write-Host "4. Proje dosyalari kopyalaniyor..."
foreach ($Folder in @("backend", "frontend", "docs", "samples", "data")) {
    if (Test-Path $Folder) {
        Copy-Item -Path $Folder -Destination "$DistDir\$Folder" -Recurse -Force
    }
}
Get-ChildItem -Path $DistDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Set-Content -Path "$DistDir\1_dxf_analiz_et.bat" -Value "@echo off`r`ncd /d %~dp0`r`n.\python_portable\python.exe -m backend.dxf.export_json`r`npause"
Set-Content -Path "$DistDir\2_3B_arayuzu_baslat.bat" -Value "@echo off`r`ncd /d %~dp0`r`nstart http://127.0.0.1:8080`r`n.\python_portable\python.exe -m backend.server`r`npause"

Write-Host "5. Smoke test yapiliyor..."
& "$PyDir\python.exe" -c "import ezdxf, numpy, backend.config; print('BASARILI: Tasinabilir paket sirket bilgisayarina hazir!')"
