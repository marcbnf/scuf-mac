# scuf-mac

Manette SCUF Envision Pro (câble USB ou récepteur sans fil) → clavier et souris, pour macOS (Apple Silicon).
Fonctionne avec tout jeu ou app qui se commande au clavier et à la souris.

## Installer

1. Télécharger le `.dmg` depuis la page **Releases**, puis glisser `SCUF` dans `Applications`.
2. L'app n'est pas signée par un compte développeur Apple, donc macOS la bloque.
   Pour l'autoriser, à refaire après chaque mise à jour :
   ```sh
   xattr -dr com.apple.quarantine /Applications/SCUF.app
   ```
3. Ouvrir `SCUF` : l'icône 🎮 apparaît dans la barre des menus.
4. Dans son menu, choisir **Autoriser SCUF dans les Réglages…** pour aller dans Confidentialité
   et sécurité > **Ignorer les protections du système et des apps** (« Accessibilité » avant
   macOS 27). Bouton `+`, choisir SCUF, puis l'accès complet et non le choix d'apps.
   Le Terminal n'a besoin d'aucune autorisation.

L'autorisation est conservée d'une mise à jour à l'autre à partir de la 1.3.1. En venant d'une
version plus ancienne, retirer SCUF de la liste avec `-`, puis l'ajouter une dernière fois.

🎮 seule : la manette est connectée. 🎮 ⚠︎ : ouvrir le menu pour voir ce qui manque.

Pour afficher les boutons sans envoyer de touches :
`/Applications/SCUF.app/Contents/MacOS/SCUF --test`

## Câble ou sans fil

Brancher la manette en USB, ou son récepteur puis allumer la manette : SCUF la reconnaît toute
seule. Si les deux sont branchés, le câble passe en premier. Quand la manette s'éteint ou sort de
portée, les touches tenues sont relâchées.

## Informations de la manette

La fenêtre de réglages affiche ce que la manette fournit : modèle, numéro de série, batterie
et version interne. La batterie est aussi dans le menu 🎮. Sans fil,
le numéro affiché est celui du récepteur. SCUF ne fait que lire ces
informations, au format décrit par [ckb-next](https://github.com/ckb-next/ckb-next) et
[OpenLinkHub](https://github.com/jurkovic-nikola/OpenLinkHub).

Sous 15 % et hors charge, une notification prévient une fois et 🎮 🪫 reste affiché. macOS demande
au premier lancement s'il faut autoriser les notifications de SCUF.

## Mettre à jour

SCUF cherche une nouvelle version au lancement, puis une fois par jour. Quand il y en a une, 🎮 ↑
s'affiche : choisir **Installer SCUF x.y.z et relancer** dans le menu. L'étape `xattr` n'est plus
nécessaire. Depuis le Terminal : `/Applications/SCUF.app/Contents/MacOS/SCUF --update`.

SCUF n'installe que des versions signées avec son certificat.

## Régler la manette

Menu 🎮 > **Régler la manette…** : la manette s'affiche en direct à gauche, l'action de chaque
entrée se choisit à droite (touche, clic, molette ou aucune). Chaque stick peut servir de
4 directions ou de souris. Rien n'est envoyé tant que cette fenêtre est au premier plan.

La vitesse et les seuils se règlent avec la barre, la case de saisie ou ses flèches.

**Gérer les profils** permet de les créer, dupliquer, renommer, supprimer, importer et exporter
(un fichier `.json` par profil). Un import ne remplace jamais un profil existant. On change de
profil depuis cette fenêtre ou le menu 🎮. Décocher **Active** libère la manette pour les autres apps.

Les réglages sont dans `~/Library/Application Support/SCUF/config.json`.

## Pourquoi pas une manette virtuelle ?

macOS réserve la création de manettes virtuelles aux apps qui ont une autorisation spéciale
d'Apple (`com.apple.developer.hid.virtual.device`), liée à un compte développeur.

## Versions

Chaque push sur `main` crée une release. Le message du dernier commit décide du numéro :

| Message | Exemple |
|---|---|
| par défaut | 1.2.3 → 1.2.4 |
| contient `[minor]` | 1.2.3 → 1.3.0 |
| contient `[major]` | 1.2.3 → 2.0.0 |
| contient `[skip ci]` | pas de release |

## Construire en local

```sh
.venv/bin/pip install -r requirements.txt pyinstaller
.venv/bin/python -m unittest
./build.sh 1.0.0
```

## Signature

Les releases sont signées avec un certificat auto-signé, toujours le même, pour que macOS
conserve l'autorisation. Il est dans les secrets GitHub `SIGN_P12_BASE64` et
`SIGN_P12_PASSWORD`, jamais dans le dépôt. Sans lui, la publication échoue. S'il est remplacé,
changer `CERTIFICATE` dans `build.sh` et redonner l'autorisation.
