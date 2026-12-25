# scuf-mac

Manette SCUF Envision Pro (câble USB) → touches clavier, pour macOS (Apple Silicon).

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

Après une mise à jour, macOS peut redemander cette autorisation : retirer SCUF de la liste
avec `-`, puis l'ajouter de nouveau.

🎮 seule : la manette est connectée. 🎮 ⚠︎ : ouvrir le menu pour voir ce qui manque.

Pour afficher les boutons sans envoyer de touches :
`/Applications/SCUF.app/Contents/MacOS/SCUF --test`

## Modifier les touches

Les touches se règlent dans `MAPPING`, en haut de `scuf.py`. Un push sur `main` produit un nouveau `.dmg`.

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
./build.sh 1.0.0
```
