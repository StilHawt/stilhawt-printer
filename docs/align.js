/* Lecture d'une feuille de motifs d'alignement — calcul intégral dans le navigateur.
 *
 * POURQUOI CE FICHIER EXISTE EN JAVASCRIPT
 *   La même mesure existe déjà en Python dans ce dépôt. Elle est portée ici pour une seule
 *   raison : que l'image de l'utilisateur ne quitte JAMAIS sa machine. Un service qui
 *   recevrait les scans devrait les héberger, les protéger, les supprimer, et demander la
 *   confiance de gens qui ne le connaissent pas. Un calcul local n'a rien à demander.
 *
 * CE QU'IL FAIT, DANS L'ORDRE
 *   carte d'encre -> seuil -> projections -> découpage en colonnes puis en motifs ->
 *   score d'ondulation par motif -> reconnaissance de la feuille -> valeurs à saisir.
 *
 * DÉTERMINISTE : aucune bibliothèque, aucun modèle, aucun appel réseau. Deux exécutions
 * sur la même image rendent le même résultat, et le code tient dans cette page.
 */
'use strict';

/* Un motif est jugé sur la PLATITUDE de son profil de densité. Les deux seuils ci-dessous
 * décident quand on refuse de trancher — c'est là que se joue l'honnêteté du verdict.
 *
 * Ils sont RELATIFS, et ils ont d'abord été absolus — c'était faux. Mesuré :
 * une même feuille scannée à 600 dpi puis à 193 dpi changeait de verdict sur une colonne,
 * parce que l'amplitude d'un profil dépend de la résolution. Un verdict qui bouge avec la
 * taille de l'image n'est pas un verdict. Rapportés au niveau des scores, ces critères sont
 * sans dimension et donnent la même réponse quelle que soit la définition. */
const ECART_NET_RELATIF = 0.15;              // écart au second, rapporté au meilleur
const AMPLITUDE_SANS_SIGNAL_RELATIVE = 0.25; // amplitude rapportée au niveau moyen
/* Zone où le relief avoisine le seuil : le classement peut basculer d'un cran selon la
 * résolution. Insoluble par déplacement du seuil (le remonter ferait basculer des colonnes
 * qui ont un vrai creux), donc SIGNALÉ — une valeur qui dépend du fichier doit être
 * annoncée comme telle. Conséquence pratique nulle : à si faible relief, l'effet est ténu. */
const RELIEF_FRONTIERE = 0.35;

const SEUIL_ENCRE = 40;             // au-dessus, le pixel porte de l'encre

/* Résolution minimale exploitable, en points par pouce.
 * MESURÉ : la même feuille lue à 194 et 290 dpi rend des valeurs identiques ; à 145 dpi,
 * deux colonnes basculent. En dessous de ce seuil, le bruit d'échantillonnage dépasse le
 * relief qu'on cherche à mesurer, et aucun réglage de seuil ne rattrape ça — le signal
 * n'est plus dans l'image. On refuse donc de répondre plutôt que de rendre des valeurs
 * qui changeraient avec la taille du fichier. Une photo de téléphone récente est très
 * au-dessus ; ce plancher n'attrape que les images redimensionnées ou trop compressées. */
const DPI_MINIMAL = 200;

/* Quantité d'encre par pixel, toutes couleurs confondues.
 * Le niveau de gris serait piégeur : le cyan et le jaune y ressortent clairs et passeraient
 * sous le seuil, faisant disparaître des colonnes entières sans que rien ne le signale. */
function carteEncre(img) {
  const n = img.width * img.height;
  const out = new Uint8Array(n);
  const d = img.data;
  for (let i = 0, j = 0; i < n; i++, j += 4) {
    const min = Math.min(d[j], d[j + 1], d[j + 2]);
    out[i] = 255 - min;
  }
  return out;
}

/* Plages contiguës où le profil dépasse le seuil. Sert pour les colonnes (projection sur x)
 * comme pour les motifs d'une colonne (projection sur y). */
/* `trouMax` comble les interruptions COURTES avant de découper. Un motif à bandes
 * horizontales marquées se fragmente sinon en tranches plus basses que `longueurMin`, qui
 * sont écartées une à une : le motif entier disparaît alors sans qu'aucune erreur ne le
 * signale. La valeur doit rester bien INFÉRIEURE à l'espace entre deux motifs, sinon on
 * soude ce qu'on cherche à séparer. */
function segments(profil, seuil, longueurMin, trouMax = 0) {
  const actif = new Uint8Array(profil.length);
  for (let i = 0; i < profil.length; i++) actif[i] = profil[i] > seuil ? 1 : 0;

  if (trouMax > 0) {
    let i = 0;
    while (i < actif.length) {
      if (!actif[i]) {
        let j = i;
        while (j < actif.length && !actif[j]) j++;
        // Seul un trou ENTOURÉ de matière est rebouché : un blanc en bord de page n'est pas
        // une interruption, c'est la fin du contenu.
        if (i > 0 && j < actif.length && j - i <= trouMax) actif.fill(1, i, j);
        i = j;
      } else i++;
    }
  }

  const segs = [];
  let debut = null;
  for (let i = 0; i < actif.length; i++) {
    if (actif[i] && debut === null) debut = i;
    else if (!actif[i] && debut !== null) {
      if (i - debut >= longueurMin) segs.push([debut, i]);
      debut = null;
    }
  }
  if (debut !== null && actif.length - debut >= longueurMin) segs.push([debut, actif.length]);
  return segs;
}

/* Détection des pavés par PROJECTION, pas par composantes connexes.
 * Les composantes connexes échouent des deux côtés en même temps : un motif très rayé se
 * fragmente en miettes, tandis que des motifs pleins et proches se soudent en une barre
 * unique. Aucun filtre de taille ne rattrape les deux. La grille, elle, est régulière. */
function detecterPaves(encre, largeur, hauteur, dpi) {
  const mm = (v) => Math.max(1, Math.round(v * dpi / 25.4));

  // Les motifs clairs sont TRAMÉS : leur encre est faite de points espacés, si bien qu'une
  // colonne de pixels sur deux est vide. On comble par une dilatation strictement
  // HORIZONTALE, qui rebouche la trame sans souder deux motifs verticalement voisins.
  // Un noyau de largeur k dilate de k/2 de CHAQUE côté. Propager k de chaque côté
  // épaissirait deux fois trop, refermerait les rayures fines et fausserait les profils :
  // c'est ce qui faisait diverger cette lecture de son équivalent Python.
  const rayon = Math.max(1, Math.floor(mm(0.6) / 2));
  const masque = new Uint8Array(largeur * hauteur);
  for (let y = 0; y < hauteur; y++) {
    const base = y * largeur;
    let reste = 0;
    for (let x = 0; x < largeur; x++) {
      if (encre[base + x] > SEUIL_ENCRE) reste = rayon;
      if (reste > 0) { masque[base + x] = 1; reste--; }
    }
    reste = 0;
    for (let x = largeur - 1; x >= 0; x--) {
      if (encre[base + x] > SEUIL_ENCRE) reste = rayon;
      if (reste > 0) { masque[base + x] = 1; reste--; }
    }
  }

  const profilX = new Float64Array(largeur);
  for (let y = 0; y < hauteur; y++) {
    const base = y * largeur;
    for (let x = 0; x < largeur; x++) profilX[x] += masque[base + x];
  }
  let maxX = 0;
  for (const v of profilX) if (v > maxX) maxX = v;

  const colonnes = segments(profilX, Math.max(10, maxX * 0.12), mm(8));
  const paves = [];
  for (const [x0, x1] of colonnes) {
    const larg = x1 - x0;
    const profilY = new Float64Array(hauteur);
    for (let y = 0; y < hauteur; y++) {
      const base = y * largeur;
      let s = 0;
      for (let x = x0; x < x1; x++) s += masque[base + x];
      profilY[y] = s;
    }
    // 1 mm de comblement : bien au-dessus des bandes blanches internes à un motif, bien en
    // dessous de l'espace qui sépare deux motifs (~1,7 mm sur les feuilles observées).
    let segs = segments(profilY, larg * 0.22, mm(1.5), mm(1.0));

    // On mesure l'ÉTENDUE (du premier au dernier pixel encré), pas le NOMBRE de colonnes
    // encrées : un motif très rayé est ajouré, et un filtre qui compte le rejetterait comme
    // une lettre — supprimant justement les motifs les plus rayés. Son étendue, elle, couvre
    // toute la colonne, alors que la lettre qui titre la colonne reste étroite.
    segs = segs.filter(([y0, y1]) => {
      let premier = -1, dernier = -1;
      for (let x = 0; x < larg; x++) {
        let encre = false;
        for (let y = y0; y < y1 && !encre; y++) if (masque[y * largeur + x0 + x]) encre = true;
        if (encre) { if (premier < 0) premier = x; dernier = x; }
      }
      return premier >= 0 && (dernier - premier + 1) >= larg * 0.70;
    });
    if (!segs.length) continue;

    // Deux motifs pleins et proches peuvent se souder. Les JETER ferait disparaître des
    // motifs en silence, et le rang — donc la valeur — deviendrait faux. On les DÉCOUPE à
    // la hauteur médiane, mesurée sur la colonne elle-même.
    const hauteurs = segs.map((s) => s[1] - s[0]).sort((a, b) => a - b);
    const hMed = hauteurs[Math.floor(hauteurs.length / 2)];
    for (const [y0, y1] of segs) {
      const h = y1 - y0;
      const parts = Math.max(1, Math.round(h / hMed));
      const pas = h / parts;
      for (let k = 0; k < parts; k++) {
        const a = Math.round(y0 + k * pas);
        const b = Math.round(y0 + (k + 1) * pas);
        paves.push({ x: x0, y: a, w: larg, h: b - a, cx: (x0 + x1) / 2, cy: (a + b) / 2 });
      }
    }
  }
  return paves;
}

/* Regroupement en colonnes nommées, dans l'ordre de LECTURE.
 * On découpe d'abord par abscisse : les colonnes sont franchement séparées en x, alors que
 * l'écart vertical entre deux bandes est du même ordre que l'écart entre deux motifs d'une
 * même colonne. Découper par y d'abord fusionnerait les bandes et tout le nommage déraperait. */
function organiser(paves) {
  if (!paves.length) return {};
  const largeurs = paves.map((p) => p.w).sort((a, b) => a - b);
  const largMed = largeurs[Math.floor(largeurs.length / 2)];
  const tolX = largMed * 0.45;

  const parX = [];
  for (const p of [...paves].sort((a, b) => a.cx - b.cx)) {
    const dernier = parX[parX.length - 1];
    if (dernier && Math.abs(p.cx - dernier[dernier.length - 1].cx) <= tolX) dernier.push(p);
    else parX.push([p]);
  }

  const blocs = [];
  for (const pile of parX) {
    const membres = pile.sort((a, b) => a.cy - b.cy);
    const ecarts = [];
    for (let i = 1; i < membres.length; i++) ecarts.push(membres[i].cy - membres[i - 1].cy);
    if (!ecarts.length) continue;
    ecarts.sort((a, b) => a - b);
    const pas = ecarts[Math.floor(ecarts.length / 2)];
    let courant = [membres[0]];
    for (let i = 1; i < membres.length; i++) {
      if (membres[i].cy - membres[i - 1].cy > pas * 1.6) { blocs.push(courant); courant = []; }
      courant.push(membres[i]);
    }
    blocs.push(courant);
  }

  const retenus = blocs.filter((b) => b.length >= 4);
  if (!retenus.length) return {};
  const hauteurs = paves.map((p) => p.h).sort((a, b) => a - b);
  const hRef = hauteurs[Math.floor(hauteurs.length / 2)];
  retenus.sort((a, b) => {
    const ba = Math.round(Math.min(...a.map((p) => p.cy)) / (hRef * 4));
    const bb = Math.round(Math.min(...b.map((p) => p.cy)) / (hRef * 4));
    return ba !== bb ? ba - bb : Math.min(...a.map((p) => p.cx)) - Math.min(...b.map((p) => p.cx));
  });

  const lettres = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
  const res = {};
  retenus.forEach((b, i) => { if (i < lettres.length) res[lettres[i]] = b; });
  return res;
}

/* Amplitude d'ondulation du profil. Plus c'est bas, plus le motif est uniforme.
 * On rogne les bords du pavé : ses propres arêtes sont des transitions franches qui
 * domineraient la mesure et masqueraient les rayures qu'on cherche. */
function scoreRayures(encre, largeur, pave, axe) {
  const mx = Math.max(1, Math.round(pave.w * 0.08));
  const my = Math.max(1, Math.round(pave.h * 0.15));
  const x0 = pave.x + mx, x1 = pave.x + pave.w - mx;
  const y0 = pave.y + my, y1 = pave.y + pave.h - my;
  if (x1 <= x0 || y1 <= y0) return Infinity;

  const n = axe === 'x' ? x1 - x0 : y1 - y0;
  const profil = new Float64Array(n);
  if (axe === 'x') {
    for (let x = x0; x < x1; x++) {
      let s = 0;
      for (let y = y0; y < y1; y++) s += encre[y * largeur + x];
      profil[x - x0] = s / (y1 - y0);
    }
  } else {
    for (let y = y0; y < y1; y++) {
      let s = 0;
      for (let x = x0; x < x1; x++) s += encre[y * largeur + x];
      profil[y - y0] = s / (x1 - x0);
    }
  }
  let moy = 0;
  for (const v of profil) moy += v;
  moy /= n;
  let va = 0;
  for (const v of profil) va += (v - moy) * (v - moy);
  return Math.sqrt(va / n);
}

/* Trois formes de profil, trois conduites. Les distinguer est le cœur du métier : rendre
 * systématiquement le minimum donnerait une valeur même quand la mesure ne dit rien, et
 * personne ne pourrait faire la différence après coup. */
function qualifier(scores) {
  const entrees = Object.entries(scores).map(([v, s]) => [parseInt(v, 10), s])
    .sort((a, b) => a[1] - b[1]);
  const [meilleur, s1] = entrees[0];
  const s2 = entrees.length > 1 ? entrees[1][1] : s1;
  const valeurs = entrees.map((e) => e[1]);
  const amplitude = Math.max(...valeurs) - Math.min(...valeurs);
  const niveau = valeurs.reduce((a, b) => a + b, 0) / valeurs.length;
  const relief = niveau > 0 ? amplitude / niveau : 0;
  const rangs = entrees.map((e) => e[0]);
  const bornes = [Math.min(...rangs), Math.max(...rangs)];

  if (relief < AMPLITUDE_SANS_SIGNAL_RELATIVE) {
    return { valeur: 0, qualite: 'plat',
      remarque: `profil plat (relief ${Math.round(relief * 100)} %) : le réglage n'a pas `
        + `d'effet mesurable — on saisit le neutre plutôt que le minimum du bruit` };
  }
  if (bornes.includes(meilleur)) {
    return { valeur: meilleur, qualite: 'bord',
      remarque: `minimum atteint à l'extrémité de la plage : l'optimum est peut-être HORS de `
        + `ce que le réglage permet, signe d'un défaut mécanique` };
  }
  if (relief < RELIEF_FRONTIERE) {
    return { valeur: meilleur, qualite: 'faible',
      remarque: `relief faible (${Math.round(relief * 100)} %) : ce réglage est proche de la `
        + `limite du mesurable et pourrait basculer d'un cran avec un autre scan — sans `
        + `conséquence notable, précisément parce que l'effet y est ténu` };
  }

  const ecart = s1 > 0 ? (s2 - s1) / s1 : 0;
  if (ecart < ECART_NET_RELATIF) {
    return { valeur: meilleur, qualite: 'serre',
      remarque: `le voisin se vaut presque (écart ${Math.round(ecart * 100)} %) : les deux `
        + `réglages sont équivalents, le choix a peu d'incidence` };
  }
  return { valeur: meilleur, qualite: 'net', remarque: '' };
}

/* Identification de la feuille par sa signature. Si aucune ne correspond, on rend null :
 * appliquer la structure d'une autre passe donnerait des valeurs crédibles et fausses. */
function reconnaitrePasse(formes, machines) {
  const nCols = Object.keys(formes).length;
  const comptes = [...new Set(Object.values(formes))].sort((a, b) => a - b);
  for (const m of machines) {
    for (const p of m.passes) {
      const sig = p.signature || {};
      const attendus = [...(sig.motifs || [])].sort((a, b) => a - b);
      if (sig.colonnes === nCols
        && attendus.length === comptes.length
        && attendus.every((v, i) => v === comptes[i])) {
        return { machine: m, passe: p };
      }
    }
  }
  return null;
}

/* Chaîne complète. `dpi` est une ESTIMATION : une image déposée ne porte pas toujours sa
 * résolution, et les seuils de détection sont exprimés en millimètres. On la déduit de la
 * largeur en supposant une feuille A4 — hypothèse annoncée à l'utilisateur, corrigeable. */
function analyser(imageData, catalogue, dpi) {
  const { width, height } = imageData;
  if (dpi < DPI_MINIMAL) {
    return { erreur: `image trop peu définie (${Math.round(dpi)} points par pouce estimés, `
      + `minimum ${DPI_MINIMAL}) : à cette taille le bruit dépasse ce qu'on mesure et le `
      + `résultat changerait d'un fichier à l'autre. Scannez la feuille, ou photographiez-la `
      + `sans réduire l'image.` };
  }
  const encre = carteEncre(imageData);
  const paves = detecterPaves(encre, width, height, dpi);
  const cols = organiser(paves);
  const noms = Object.keys(cols).sort();
  if (!noms.length) {
    return { erreur: "aucune colonne de motifs détectée — vérifier que la feuille est entière, "
      + "à plat et bien éclairée" };
  }

  const formes = {};
  for (const n of noms) formes[n] = cols[n].length;

  const trouve = reconnaitrePasse(formes, catalogue.machines);
  if (!trouve) {
    return {
      inconnue: true, formes,
      erreur: `feuille non reconnue : ${noms.length} colonnes de `
        + `${[...new Set(Object.values(formes))].sort((a, b) => a - b).join(' et ')} motifs `
        + `ne correspond à aucune machine du catalogue`,
    };
  }

  const { machine, passe } = trouve;
  const resultats = [];
  passe.colonnes.forEach((decl, i) => {
    const membres = cols[noms[i]];
    const haut = Math.floor((membres.length - 1) / 2);
    const scores = {};
    membres.forEach((p, rang) => { scores[haut - rang] = scoreRayures(encre, width, p, decl.axe); });
    const q = qualifier(scores);
    const [bas, sommet] = decl.plage;
    if (q.valeur < bas || q.valeur > sommet) {
      resultats.push({ nom: decl.nom, valeur: 0, qualite: 'hors_plage',
        remarque: `valeur hors de la plage ${bas}..${sommet} — neutre appliqué` });
    } else {
      resultats.push({ nom: decl.nom, ...q });
    }
  });

  return { machine, passe, colonnes: resultats };
}

/* Les étapes intermédiaires sont exposées volontairement : sans elles, un écart de résultat
 * avec la version Python ne peut se diagnostiquer qu'en devinant. */
window.StilhawtPrinter = {
  analyser, reconnaitrePasse, qualifier, carteEncre, segments, detecterPaves, organiser,
};
