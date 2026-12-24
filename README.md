# scuf-mac

Manette SCUF Envision Pro (câble USB) → touches clavier, pour macOS (Apple Silicon).

## Installer

1. Télécharger le `.dmg` depuis la page **Releases**, puis glisser `SCUF` dans `Applications`.
2. L'app n'est pas signée par un compte développeur Apple, donc macOS la bloque.
   Pour l'autoriser, à refaire après chaque mise à jour :
   ```sh
   xattr -dr com.apple.quarantine /Applications/SCUF.app
   ```
3. Ouvrir `SCUF` : une fenêtre Terminal se lance. Au premier démarrage, autoriser le Terminal
   dans Réglages Système > Confidentialité et sécurité > Accessibilité, puis relancer.

`Ctrl+C` dans la fenêtre Terminal pour quitter.

Pour afficher les boutons sans envoyer de touches :
`/Applications/SCUF.app/Contents/MacOS/scuf --test`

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
