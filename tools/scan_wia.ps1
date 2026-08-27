# Scanne une page via WIA (scanner USB/reseau) vers un fichier, SANS interface graphique.
#
# Pourquoi : lire un document a l'ecran depuis une PHOTO de telephone ajoute trois defauts
# qui n'ont rien a voir avec le document (perspective, flou de bouge, ombre portee). Pour
# un motif d'alignement ou une mire, ces defauts se confondent avec ce qu'on cherche a
# mesurer. Le scanner rend une image plane, eclairee uniformement, a resolution connue.
#
#   .\scan_wia.ps1 -Out C:\tmp\page.png
#   .\scan_wia.ps1 -Out C:\tmp\page.png -Dpi 600
#   .\scan_wia.ps1 -List                       # enumere les scanners et sort

[CmdletBinding()]
param(
    [string]$Out = '',
    [int]$Dpi = 300,
    [string]$DeviceId = '',
    [switch]$List
)

# Constantes WIA (pas de using namespace en PS 5.1 : on les pose en clair).
$WIA_SCANNER          = 1
$WIA_HORIZONTAL_DPI   = 6147
$WIA_VERTICAL_DPI     = 6148
$WIA_HORIZONTAL_EXT   = 6151
$WIA_VERTICAL_EXT     = 6152
$WIA_INTENT_COLOR     = 1
$WIA_FORMAT_PNG       = '{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}'

$dm = New-Object -ComObject WIA.DeviceManager
$scanners = @($dm.DeviceInfos | Where-Object { $_.Type -eq $WIA_SCANNER })

if ($List -or -not $Out) {
    "scanners detectes : $($scanners.Count)"
    foreach ($d in $scanners) {
        $nom = ''
        foreach ($p in $d.Properties) { if ($p.Name -eq 'Name') { $nom = $p.Value } }
        "  $($d.DeviceID)  =  $nom"
    }
    if (-not $Out) { "`n(aucun -Out fourni : rien scanne)" }
    exit 0
}

if ($scanners.Count -eq 0) { Write-Error "aucun scanner WIA detecte"; exit 1 }

$info = if ($DeviceId) { $scanners | Where-Object { $_.DeviceID -eq $DeviceId } | Select-Object -First 1 }
        else { $scanners[0] }
if (-not $info) { Write-Error "scanner introuvable : $DeviceId"; exit 1 }

$nom = ''
foreach ($p in $info.Properties) { if ($p.Name -eq 'Name') { $nom = $p.Value } }
"scanner : $nom"
"dpi     : $Dpi"

$dev = $info.Connect()
$item = $dev.Items.Item(1)

# L'etendue se calcule APRES le dpi : elle s'exprime en pixels, donc elle depend de lui.
# Posee avant, elle serait recalculee par le pilote et le scan sortirait tronque.
function Set-WiaProp($props, $id, $valeur) {
    foreach ($p in $props) { if ($p.PropertyID -eq $id) { $p.Value = $valeur; return $true } }
    return $false
}
[void](Set-WiaProp $item.Properties $WIA_HORIZONTAL_DPI $Dpi)
[void](Set-WiaProp $item.Properties $WIA_VERTICAL_DPI   $Dpi)
[void](Set-WiaProp $item.Properties $WIA_HORIZONTAL_EXT ([int]($Dpi * 8.27)))   # A4 : 210 mm
[void](Set-WiaProp $item.Properties $WIA_VERTICAL_EXT   ([int]($Dpi * 11.69)))  # A4 : 297 mm

$dialog = New-Object -ComObject WIA.CommonDialog
$image = $dialog.ShowTransfer($item, $WIA_FORMAT_PNG, $true)
if (-not $image) { Write-Error "transfert echoue (feuille absente ? capot ouvert ?)"; exit 1 }

if (Test-Path $Out) { Remove-Item $Out -Force }
$dossier = Split-Path $Out -Parent
if ($dossier -and -not (Test-Path $dossier)) { New-Item -ItemType Directory -Path $dossier -Force | Out-Null }
$image.SaveFile($Out)

$fi = Get-Item $Out
"ecrit   : $($fi.FullName)  ($([Math]::Round($fi.Length/1MB,1)) Mo)  $($image.Width)x$($image.Height) px"
