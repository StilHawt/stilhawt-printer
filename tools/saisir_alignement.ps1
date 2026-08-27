# Saisit les valeurs d'alignement dans le formulaire Canon IJ Printer Assistant Tool.
#
# Pourquoi un script plutot que dix clics : les combos de ce formulaire sont dessines par
# l'application et n'exposent AUCUN pattern UIA (ni Value ni Selection). On ne peut donc pas
# leur affecter une valeur ; on ne peut que donner le focus et incrementer au clavier. Fait
# a la main, c'est dix occasions de se tromper d'un cran sans s'en apercevoir. Ici chaque
# champ est RELU apres saisie, et le script echoue bruyamment si un champ n'a pas pris.
#
#   .\saisir_alignement.ps1 -Valeurs "A=0,B=2,C=1,D=-5,E=5,F=4,G=3,H=3,I=-3,J=5"
#   .\saisir_alignement.ps1 -Lire        # se contente d'afficher l'etat courant

[CmdletBinding()]
param(
    [string]$Valeurs = '',
    [switch]$Lire
)

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase

$FENETRE = 'Canon IJ Printer Assistant Tool'
$LETTRES = @('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J')
# Les ordonnees sont RELEVEES a chaque lecture, jamais codees en dur : la fenetre peut
# etre deplacee entre deux etapes, et cliquer a une position perimee saisirait la valeur
# dans la mauvaise colonne sans que rien ne l'indique.
$POS = @{}
$X = 1095
# Ces deux utilitaires (clic OS, mise au premier plan) ne sont pas fournis par ce depot :
# la saisie automatique est un CONFORT, pas le coeur. Sans eux, `align.py` rend les valeurs
# et il reste a les saisir a la main, ce qui prend trente secondes.
$OS = if ($env:PRINTER_OS_TOOLS) { $env:PRINTER_OS_TOOLS } else { Join-Path $PSScriptRoot 'os' }

function Get-Champs {
    # Rend @{ lettre = valeur }. Les champs sont apparies aux lettres par leur ORDRE
    # VERTICAL, et le script exige d'en trouver exactement dix : si l'ecran affiche autre
    # chose que le formulaire attendu, on prefere ne rien reconnaitre plutot que d'ecrire
    # une valeur dans un champ qu'on aurait mal identifie.
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $cond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, $FENETRE)
    $w = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
    if (-not $w) { return $null }
    $all = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                      [System.Windows.Automation.Condition]::TrueCondition)
    $trouves = @()
    foreach ($e in $all) {
        $n = $e.Current.Name
        if ($n -notmatch '^\s*[+-]?\d+\s*$') { continue }
        $b = $e.Current.BoundingRectangle
        if ($b.X -lt 1000) { continue }
        $trouves += [pscustomobject]@{
            Valeur = [int]$n.Trim()
            Cy     = [int]($b.Y + $b.Height / 2)
        }
    }
    $trouves = @($trouves | Sort-Object Cy)
    if ($trouves.Count -ne $LETTRES.Count) { return @{} }
    $res = @{}
    for ($i = 0; $i -lt $LETTRES.Count; $i++) {
        $res[$LETTRES[$i]] = $trouves[$i].Valeur
        $POS[$LETTRES[$i]] = $trouves[$i].Cy
    }
    return $res
}

function Show-Etat($etat) {
    ($LETTRES | ForEach-Object {
        if ($etat.ContainsKey($_)) { "$_=$($etat[$_])" } else { "$_=?" }
    }) -join '  '
}

$etat = Get-Champs
if ($null -eq $etat) { Write-Error "fenetre '$FENETRE' introuvable"; exit 1 }
"courant : $(Show-Etat $etat)"
if ($Lire -or -not $Valeurs) { exit 0 }

$cibles = @{}
foreach ($p in $Valeurs.Split(',')) {
    $kv = $p.Split('=')
    if ($kv.Count -ne 2) { Write-Error "paire invalide : $p"; exit 1 }
    $lettre = $kv[0].Trim().ToUpper()
    if ($LETTRES -notcontains $lettre) { Write-Error "colonne inconnue : $lettre"; exit 1 }
    $v = [int]$kv[1]
    if ($v -lt -5 -or $v -gt 5) { Write-Error "$lettre hors plage (-5..+5) : $v"; exit 1 }
    $cibles[$lettre] = $v
}

& python "$OS\os_focus.py" front $FENETRE | Out-Null
Start-Sleep -Milliseconds 700

foreach ($lettre in ($cibles.Keys | Sort-Object)) {
    $cible = $cibles[$lettre]
    for ($essai = 1; $essai -le 4; $essai++) {
        $etat = Get-Champs
        $courant = if ($etat.ContainsKey($lettre)) { $etat[$lettre] } else { $null }
        if ($null -eq $courant) { Write-Warning "$lettre : champ illisible"; break }
        if ($courant -eq $cible) { break }

        & python "$OS\os_click.py" click $X $POS[$lettre] | Out-Null
        Start-Sleep -Milliseconds 350
        $delta = $cible - $courant
        $touche = if ($delta -gt 0) { '{UP}' } else { '{DOWN}' }
        for ($i = 0; $i -lt [Math]::Abs($delta); $i++) {
            [System.Windows.Forms.SendKeys]::SendWait($touche)
            Start-Sleep -Milliseconds 120
        }
        Start-Sleep -Milliseconds 300
    }
    $etat = Get-Champs
    $final = if ($etat.ContainsKey($lettre)) { $etat[$lettre] } else { 'illisible' }
    $marque = if ("$final" -eq "$cible") { 'ok' } else { 'ECHEC' }
    "{0} : vise {1,3}  obtenu {2,3}  {3}" -f $lettre, $cible, $final, $marque
}

$etat = Get-Champs
"`nfinal   : $(Show-Etat $etat)"
$ko = @($cibles.Keys | Where-Object { -not $etat.ContainsKey($_) -or $etat[$_] -ne $cibles[$_] })
if ($ko.Count -gt 0) {
    Write-Error "champs non conformes : $($ko -join ', ') - NE PAS valider le formulaire"
    exit 1
}
"tous les champs conformes"
