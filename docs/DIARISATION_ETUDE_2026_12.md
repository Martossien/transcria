# Diarisation des réunions à plus de 8 voix — étude de décembre 2026

> **Statut** : étude close, mesures faites le 26 décembre 2026. Deux suites retenues (§ 7) :
> la première est livrée avec ce document, la seconde reste à décider.
> **Pourquoi ce document** : pour que les choix à venir sur la diarisation soient jugés sur des
> mesures, et pour éviter de refaire les essais qui n'ont rien donné.

## 1. La question

Sur les réunions à plus de 8 personnes, les utilisateurs signalent des paroles attribuées au
mauvais locuteur, ce qui gêne la lecture de la transcription. TranscrIA diarise avec Nemotron 3
jusqu'à 8 voix et avec pyannote (`community-1`) au-delà. La question était double : peut-on faire
mieux en combinant les techniques disponibles, et sommes-nous sur le bon chemin ?

## 2. Résumé

- **pyannote reste le meilleur outil libre mesuré** sur nos réunions à plus de 8 voix. Aucune des
  onze pistes essayées ne le bat de façon fiable.
- **Il est au plafond de ses empreintes vocales** : même avec un regroupement parfait, ses
  empreintes ne permettent pas de faire mieux que ce qu'il fait déjà (§ 5.2). L'écart avec les
  meilleurs systèmes vient du modèle, pas de l'algorithme.
- **Un défaut a été trouvé chez nous** : quand l'utilisateur saisit un nombre ou une fourchette de
  locuteurs, pyannote bascule sur un regroupement de secours qui dégrade souvent le résultat,
  parfois lourdement, y compris quand la saisie est juste (§ 6).
- **Un signal utile a été trouvé** : là où pyannote et Nemotron 3 ne sont pas d'accord, l'attribution
  est nettement moins fiable. Il ne corrige rien, mais permet de dire au lecteur où se méfier (§ 5.1).

## 3. Méthode

### 3.1 Enregistrements

| Jeu | Contenu | Voix | Durée | Langue |
|---|---|---|---|---|
| Réunion privée, 4 fenêtres (A à D) | une même réunion réelle, annotée à la main | 10 à 19 | 35 min chacune | français |
| Réunion privée, 8 fenêtres courtes | la même réunion | 5 à 11 | 5 min chacune | français |
| ICSI Meeting Corpus (Bmr019, Bsr001, Bmr028, Bed016) | corpus public, micro de table | 9 à 10 | 47 à 60 min | anglais |
| AMI Corpus (IS1009b, TS3003c, EN2002a, ES2011d, IS1003c) | corpus public, mixage des micros-casques | 4 | 30 à 38 min | anglais |

La réunion privée n'est ni publiée ni décrite ici. Les corpus ICSI et AMI sont publics
(licence CC BY 4.0) : les mesures faites sur eux sont reproductibles.

### 3.2 Métrique

**Part du temps de parole attribuée à la bonne personne.** La parole est découpée en pas de
100 ms ; chaque voix trouvée est appariée à au plus une voix réelle (appariement optimal un pour
un) ; on compte le temps bien attribué, rapporté au temps de parole que le système a couvert.
Une « voix trouvée » est une voix qui parle au moins 5 secondes.

Ce n'est pas le DER des publications : les chiffres ne se comparent pas à ceux de la littérature.
La métrique pénalise le découpage d'une personne en deux voix autant que la fusion de deux
personnes en une.

### 3.3 Limites à garder en tête

- **Cinq réunions indépendantes** de plus de 8 voix seulement : les quatre fenêtres A à D viennent
  de la même réunion. Les tendances sont nettes, les décimales ne le sont pas.
- **Une seule réunion en français.** Les écarts entre le français et l'anglais peuvent tenir à la
  langue, à la prise de son ou à cette réunion en particulier.
- Tout a été mesuré sur une seule machine, avec pyannote.audio 4.0.4 puis 4.2.0 (résultats
  identiques entre les deux versions sur la fenêtre de contrôle) et audio.cpp 0.9.9.

## 4. Point de départ : pyannote et Nemotron 3

| Enregistrement (voix réelles) | pyannote | Nemotron 3 |
|---|---|---|
| A (19) | 0,75 | 0,72 |
| B (12) | 0,86 | 0,73 |
| C (14) | 0,83 | 0,56 |
| D (10) | 0,89 | 0,88 |
| Bmr019 (9) | 0,84 | 0,84 |
| Bsr001 (9) | 0,78 | 0,72 |
| Bmr028 (9) | 0,82 | 0,84 |
| Bed016 (10) | 0,84 | 0,86 |

Nemotron 3 sort 8 voix sur chacun de ces enregistrements : c'est sa limite de construction. Il
reste pourtant proche de pyannote sur les réunions à 9 ou 10 voix, et le dépasse sur deux d'entre
elles. Une règle « Nemotron sature à 8 voix, donc on passe à pyannote » n'est donc pas validée
par ces mesures. Nemotron 3 met environ 7 secondes pour 35 minutes d'audio, pyannote environ 37.

## 5. Ce qui a été essayé

### 5.1 Faire voter les deux diariseurs

On aligne les voix de pyannote et de Nemotron 3, puis on sépare le temps où ils désignent la même
personne du temps où ils divergent.

| | Part du temps | Attribution juste |
|---|---|---|
| Les deux sont d'accord | 59 à 91 % | 0,84 à 0,93 |
| Ils divergent | 9 à 41 % | pyannote 0,29 à 0,73 ; Nemotron 3 0,09 à 0,48 |

Le signal tient sur les 8 enregistrements et dans les deux langues. **Il ne permet pas de
corriger** (dans le désaccord, aucun des deux n'est fiable), mais il désigne les passages douteux.
Réserve : quand le désaccord atteint 40 % du temps, un marquage « locuteur incertain » perd son
intérêt. Il faudra resserrer le signal avant de l'afficher.

### 5.2 Regrouper à nouveau les voix avec d'autres empreintes

Idée : garder le découpage en tours, recalculer une empreinte vocale par tour (WeSpeaker, puis
ReDimNet2, fournis par audio.cpp) et regrouper à nouveau.

Avant de comparer des algorithmes de regroupement, nous avons mesuré leur **plafond** : en
connaissant les vraies voix, quelle attribution obtient-on en rattachant chaque tour à la voix
réelle la plus proche ? Résultat : 0,74 à 0,89 selon l'enregistrement, soit le niveau de pyannote
à trois points près au plus sur les 8. Aucun regroupement, si bon soit-il, ne peut donc dépasser
pyannote avec ces empreintes. Les variantes essayées (regroupement spectral de NeMo, repli par
fenêtres glissantes) ont été abandonnées sur ce constat.

Une première lecture, erronée, concluait que « le découpage en tours n'est pas le problème »,
parce qu'un oracle sur les tours donnait 0,99. Le même oracle sur des blocs de durée fixe donne
aussi 0,99 : la mesure ne prouvait rien. Ce qui est établi, c'est que la justesse dépend de la
durée du tour : 0,29 pour les tours de moins d'une seconde, 0,65 entre 2 et 4 secondes, 0,97
au-delà de 8 secondes. Les erreurs se concentrent dans les prises de parole brèves.

### 5.3 Régler pyannote

- **Filtre des voix brèves** (`min_active_ratio`, 0,2 par défaut, essayé à 0,15, 0,1 et 0,05) :
  aucun gain, et une perte de 4 points sur la fenêtre A à 0,1. Abandonné.
- **Seuils du regroupement** : déjà mesurés en juin 2026 sans gain, non repris.
- **Imposer le nombre de locuteurs** : voir § 6, c'est le défaut trouvé.

### 5.4 Autres projets libres, lus dans leur code

| Projet | Constat |
|---|---|
| eDIAR | gain quasi nul sur de vraies réunions |
| DiariZen | même regroupement et mêmes réglages que nous ; son avance vient de son modèle de segmentation, dont les poids sont sous licence non commerciale |
| 3D-Speaker, FunASR | rien de transposable sans réentraînement |

Le service payant de l'éditeur de pyannote annonce de meilleurs résultats, mais son modèle est
fermé : rien à examiner. Il n'a pas été essayé, le corpus privé ne devant pas quitter la machine.

### 5.5 Moteurs « une passe » d'audio.cpp (texte et locuteurs ensemble)

| | Réunion française (A à D) | ICSI | Durée par enregistrement |
|---|---|---|---|
| pyannote (rappel) | 0,75 à 0,89 | 0,78 à 0,84 | environ 40 s |
| Nemotron 3.5 Transcribe | 0,61 à 0,86 | 0,67 à 0,87 | environ 3 min |
| MOSS Transcribe-Diarize | 0,54 à 0,84 | 0,76 à 0,87 (3 sur 4) | 8 à 21 min |
| VibeVoice ASR | 0,75 à 0,86, parole à moitié traitée sur 3 fenêtres | 0,41 à 0,79 | 5 à 25 min |

Nemotron 3.5 et MOSS ne dépassent pas 8 voix. Ils égalent ou dépassent pyannote sur certaines
réunions anglaises et décrochent sur la réunion française. VibeVoice est le seul à trouver plus
de 8 voix, mais il laisse de côté une grande partie de la parole ou mélange les voix sur les
enregistrements longs. Aucun n'est retenu.

## 6. Le défaut trouvé : le regroupement de secours de pyannote

Quand on donne à pyannote un nombre de locuteurs (`num_speakers`) ou une fourchette
(`min_speakers`, `max_speakers`) et que son regroupement normal trouve un nombre de voix hors de
cette contrainte, il recommence avec un regroupement de secours (KMeans) forcé au nombre demandé.
TranscrIA transmet la fourchette saisie par l'utilisateur à l'étape Résumé, et applique par défaut
une fourchette de 2 à 20.

Mesure sur les 21 enregistrements, avec cinq saisies possibles : fourchette juste à ±2, fourchette
large à ±5, nombre exact, fourchette trop basse, fourchette trop haute.

| Saisie | Cas où le secours se déclenche | Dégrade | Améliore | Effet moyen | Pire cas | Meilleur cas |
|---|---|---|---|---|---|---|
| Plausible (juste, large ou exacte) | 22 sur 63 | 12 | 9 | −8 points | −35 | +5 |
| Fausse (trop basse ou trop haute) | 40 sur 42 | 37 | 0 | −14 points | −46 | 0 |

Sur les 8 enregistrements longs, avec le nombre **exact** de locuteurs :

| Enregistrement (voix réelles) | Sans rien saisir | Nombre exact saisi |
|---|---|---|
| A (19) | 0,75 | 0,48 |
| B (12) | 0,86 | 0,67 |
| C (14) | 0,83 | 0,76 |
| D (10) | 0,89 | 0,77 |
| Bmr019 (9) | 0,84 | 0,75 |
| Bsr001 (9) | 0,78 | 0,78 |
| Bmr028 (9) | 0,82 | 0,76 |
| Bed016 (10) | 0,84 | 0,49 |

Ce qu'on en retient :

- **Forcer le bon nombre ne retrouve pas les voix manquantes.** Sur la fenêtre A, 4 voix réelles
  sont retrouvées avec le nombre exact, contre 7 sans rien saisir : le secours découpe les voix
  déjà trouvées.
- **Les gains existent mais sont petits** (1 à 5 points), surtout sur les fenêtres de 5 minutes
  et quand pyannote s'est trompé d'une ou deux voix.
- **Sur les réunions à 4 voix**, pyannote trouve seul le bon nombre dans 4 cas sur 5 : la saisie
  ne change rien. Dans le cinquième, elle gagne 1,5 point.
- **Aucune règle simple ne trie les bons cas.** « Seulement si l'écart est d'une ou deux voix »
  ne tient pas : sur les réunions longues, un écart d'une voix dégrade déjà de 6 points.
- **Notre fourchette par défaut (2 à 20) déclenche aussi le secours** quand pyannote ne trouve
  qu'une voix : observé sur une fenêtre de 5 minutes.

Ces mesures contredisent une affirmation antérieure de notre documentation, tirée de fenêtres
courtes en juin 2026, selon laquelle le nombre exact donnait le meilleur résultat.

## 7. Suites retenues

1. **Livré : l'indication de locuteurs n'est plus imposée à pyannote** (ni la saisie de
   l'utilisateur, ni la fourchette par défaut). Elle sert toujours au choix automatique entre
   Nemotron 3 et pyannote, et l'aide du champ le dit. Contrepartie assumée : on renonce aux
   petits gains du § 6 (1 à 5 points, dans 9 cas sur 105). Les réunions à 2 ou 3 voix n'ont
   pas été mesurées.
2. **Signaler les passages où les deux diariseurs divergent** (§ 5.1), après avoir resserré le
   signal. Forme à décider : un signalement dans les points de relecture plutôt qu'un changement
   du nom du locuteur.

## 8. Ce qu'il ne faut pas entreprendre

D'après cette étude, chacune de ces pistes coûterait beaucoup pour un gain non démontré :
forker pyannote, réentraîner un modèle de segmentation, reprendre DiariZen, intégrer eDIAR,
ajouter un second regroupement par-dessus pyannote, remplacer la diarisation par un moteur
« une passe ».

## 9. Reproduire

Les scripts du banc ne sont pas versionnés. Pour refaire les mesures publiques : télécharger les
réunions ICSI et AMI citées au § 3.1 avec leurs annotations, convertir l'audio en WAV mono
16 kHz, puis appliquer la métrique du § 3.2 aux tours produits par chaque diariseur. Pour le § 6,
appeler pyannote avec et sans `num_speakers`, `min_speakers` et `max_speakers`.
