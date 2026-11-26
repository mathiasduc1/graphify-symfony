# graphify-symfony

Un graphe de code pour une application Symfony : l'AST PHP de [graphify](https://pypi.org/project/graphifyy/),
plus ce que le PHP seul ne montre pas — le **conteneur compilé** (services, décorateurs, stacks, alias,
injections), les **routes**, **Messenger**, les **workflows** et les couches **deptrac**.

Ce dépôt accompagne le talk AFUP *« Symfony Stack : quand la configuration devient architecture »*
(Mathias Duchossoy). Il contient un seul dossier utile, [`scripts/graphify/`](scripts/graphify), à copier
dans votre projet, et un skill d'agent, [`SKILL.md`](SKILL.md).

## Pourquoi

Une application en Clean Architecture compte beaucoup de petites classes. Ouvrir l'une d'elles ne dit pas
quelle composition sera réellement injectée : l'assemblage vit dans la configuration Symfony.

```yaml
registration_register_use_case:
    stack:
        - App\Registration\RegisterWithPresentation: ~
        - App\Registration\RegisterWithAccessGuard: ~
        - '@registration_register_handling'
```

graphify lit le PHP : il voit les classes et le contrat, pas cette stack. Ce dossier ajoute au graphe ce que
Symfony a **compilé** :

```text
stack registration_register_use_case
└─ aliases → .registration_register_use_case.0 (RegisterWithPresentation)
             └─ decorates → .registration_register_use_case.1 (RegisterWithAccessGuard)
                            └─ decorates → .registration_register_use_case.2.registration_register_handling.0 (RegisterWithTransaction)
                                           └─ decorates → ….0.inner (Register)
stack registration_register_use_case ─ includes_stack → stack registration_register_handling
RegistrationController ─ injects → .registration_register_use_case.0
```

La source est le conteneur compilé, pas les fichiers YAML : c'est ce que `debug:container` montre, autowiring,
`_defaults`, `imports` et attributs compris.

## Ce que le graphe contient

| Relation | Sens | Source |
|---|---|---|
| `instance_of` | ce service est une instance de cette classe | conteneur compilé |
| `injects` | ce service reçoit ce service par son constructeur ou un setter | conteneur compilé |
| `decorates` | ce service enveloppe ce service ; à suivre pour parcourir une chaîne de décorateurs | conteneur compilé |
| `aliases` | ce nom (interface, classe, stack) se résout vers ce service | conteneur compilé |
| `includes_stack` | cette stack référence cette autre stack (ses frames y sont clonées) | conteneur compilé |
| `routes_to` | ce message part vers ce transport Messenger | conteneur compilé |
| `contains`, `transitions_to`, `supports` | places, transitions et classe supportée d'un workflow | conteneur compilé |
| `serves` | cette route appelle cette méthode de contrôleur | `debug:router` |
| `in_layer`, `may_depend_on` | couche deptrac d'une classe, dépendances autorisées entre couches | deptrac |

Chaque service du projet est un nœud (`service <Classe>`, ou `<id> (<Classe>)` quand l'id n'est pas le nom
de la classe). Chaque stack déclarée est un nœud `stack <id>`, y compris une stack `decorates_tag`
(Symfony 8.1+), clonée par Symfony pour chaque service tagué. Toutes ces relations sont déterministes
(`EXTRACTED`) : aucune n'est devinée par un LLM, aucune clé d'API n'est nécessaire.

## Prérequis

- un dépôt git ;
- `uv` (il installe Python 3.13 tout seul), ou un Python 3.11+ ;
- une application Symfony dont l'environnement `dev` se compile : `php bin/console cache:warmup --env=dev`
  doit passer, en local ou dans Docker ;
- deptrac, seulement si vous voulez les couches.

## Installation

Depuis la racine de votre projet :

```bash
git clone https://github.com/mathiasduc1/graphify-symfony /tmp/graphify-symfony
mkdir -p scripts
cp -R /tmp/graphify-symfony/scripts/graphify scripts/graphify
cp scripts/graphify/graph.spec.example.json scripts/graphify/graph.spec.json
echo "graphify-out/" >> .gitignore
```

Remplissez `scripts/graphify/graph.spec.json` (voir plus bas), puis commitez le dossier et le `.gitignore` :
`rebuild` refuse un checkout qui a des modifications suivies. Commitez ou ignorez aussi les fichiers que
l'installation de l'application a pu générer sous `config/` (par exemple `config/reference.php`).

```bash
git add scripts/graphify .gitignore
git commit -m "Ajoute le graphe de code"
scripts/graphify/code-graph install
scripts/graphify/code-graph rebuild
```

Le graphe est dans `graphify-out/` : `graph.json`, `GRAPH_REPORT.md`, `graph.html`.

Pour qu'un agent de code (Claude Code ou autre) s'en serve, copiez le skill :

```bash
mkdir -p .claude/skills/code-graph
cp /tmp/graphify-symfony/SKILL.md .claude/skills/code-graph/SKILL.md
```

## Configuration

`graph.spec.json`, à côté de `code-graph`. Tous les chemins sont relatifs à la racine du dépôt.

```json
{
  "branch": "main",
  "ast": [
    {"path": "src", "suffixes": [".php"]},
    {"path": "config", "suffixes": [".php"]}
  ],
  "symfony": {
    "app_dir": ".",
    "exec": [],
    "docker_mount": null,
    "kernel_container": "App_KernelDevDebugContainer"
  },
  "deptrac": null
}
```

| Clé | Rôle |
|---|---|
| `branch` | la branche dont le graphe est la carte ; `rebuild` refuse de tourner sur une autre |
| `ast` | les fichiers lus par graphify : un chemin, des suffixes, et un `glob` facultatif |
| `symfony.app_dir` | le dossier qui contient `bin/console` et `composer.json` |
| `symfony.exec` | le préfixe qui exécute une commande dans l'application : `[]` en local |
| `symfony.docker_mount` | facultatif : `{"container": "…", "path": "…"}` vérifie que le conteneur monte bien ce checkout |
| `symfony.kernel_container` | le nom du conteneur compilé ; à changer si le kernel n'est pas `App\Kernel` |
| `symfony.cache_dir` | le cache `dev`, relatif à `app_dir` (`var/cache/dev` par défaut) ; il doit être lisible depuis ce checkout, pas dans un volume Docker nommé |
| `deptrac` | facultatif : `{"command": […], "configs": [{"path", "suffixes", "glob"}]}` |

L'application tourne dans Docker Compose, dans un sous-dossier `app/`, avec deptrac :

```json
{
  "branch": "develop",
  "ast": [{"path": "app/src", "suffixes": [".php"]}],
  "symfony": {
    "app_dir": "app",
    "exec": ["docker", "compose", "exec", "-T", "php"],
    "docker_mount": {"container": "myapp-php-1", "path": "/srv/app"}
  },
  "deptrac": {
    "command": ["vendor/bin/deptrac"],
    "configs": [{"path": "app", "suffixes": [".yaml"], "glob": "deptrac*.yaml"}]
  }
}
```

Avec `exec`, les commandes `php bin/console …` et deptrac partent dans le conteneur ; le conteneur compilé est
ensuite lu sur le disque de l'hôte, d'où le montage. Avec un seul fichier `deptrac.yaml`, une couche s'appelle
`<Couche> layer` ; avec plusieurs `deptrac-<module>.yaml`, elle s'appelle `<module> :: <Couche> layer`.

## Commandes

| Commande | Effet |
|---|---|
| `code-graph install` | crée `graphify-out/.venv` et installe les dépendances épinglées |
| `code-graph rebuild [--force]` | reconstruit et publie le graphe |
| `code-graph status` | le commit du graphe et son retard sur `branch` |
| `code-graph query "<termes>"` | les nœuds liés à ces termes |
| `code-graph path "<A>" "<B>"` | le chemin entre deux nœuds |
| `code-graph explain "<Symbole>"` | le voisinage d'un nœud |
| `code-graph affected "<id ou fichier>"` | ce qui dépend d'un nœud |
| `code-graph test` | les tests de l'outil |

Codes de sortie : `0` ok, `1` refusé, `2` outillage non installé, `3` pas de graphe, `64` mauvais usage.

`CODE_GRAPH_OUT` (chemin absolu) déplace le dossier de sortie ; `CODE_GRAPH_SPEC` pointe vers une autre
configuration ; `CODE_GRAPH_PYTHON` choisit l'interpréteur de `install`.

## Reconstruction

`rebuild` refuse de tourner, sans rien publier, quand :

- il est lancé depuis un worktree lié : lancez-le depuis le checkout principal ;
- le checkout principal n'est pas sur `branch`, ou a des modifications suivies ;
- des fichiers non suivis existent sous les chemins `ast`, sous `<app_dir>/config` ou en `<app_dir>/.env.local` :
  ils nourrissent l'AST ou le conteneur ;
- le conteneur Docker n'est pas démarré ou ne monte pas ce checkout (si `docker_mount` est configuré) ;
- le conteneur compilé ou son journal de compilation manque après le `cache:warmup` (kernel, `cache_dir`, ou un
  kernel sans debug : seul `APP_DEBUG=1` écrit ce fichier), ou ils ne viennent pas de la même compilation (plus de
  120 secondes d'écart) ;
- la version installée de graphify n'est pas celle épinglée ;
- une autre reconstruction tourne sur ce checkout ;
- le checkout change pendant la reconstruction : les gardes sont revérifiées juste avant la publication.

Il chauffe le cache `dev`, extrait l'AST PHP, lit le conteneur compilé et son journal (les services que Symfony
retire comme inutilisés sont écartés), `debug:router` et deptrac, puis publie `graph.json`, `GRAPH_REPORT.md`
et `code-graph.status.json` par fichiers temporaires. `graph.html` est exporté après : s'il échoue, un
avertissement s'affiche et le graphe reste publié.

graphify refuse un graphe qui a moins de nœuds que celui publié : `--force` lève ce refus quand la perte est
voulue (un module sorti du corpus, par exemple).

## Versions de Symfony

Vérifié sur Symfony **7.4** et **8.1** par des conteneurs réellement compilés
(`scripts/graphify/tests/fixtures/`, régénérables avec `generate.sh`). Sur une autre version, `rebuild`
avertit et publie quand même : comparez alors les nœuds `stack` avec `debug:container`.

Les nœuds `stack` et la relation `includes_stack` reposent sur le nommage interne de Symfony
(`.<stack>.<rang>`, `.stack.<service tagué>.<stack>`).

## Limites

- **Le graphe oriente, les sources prouvent.** Avant toute conclusion, relisez le PHP et la configuration.
- Le graphe est celui du conteneur `dev` de `branch` au dernier `rebuild` : les surcharges `when@prod` n'y sont pas.
- Les itérateurs et locators tagués, et les fabriques, ne sont pas représentés comme injections.
- Les routes dont le contrôleur est hors du projet (vendor, profiler, contrôleur déclaré par id de service) sont ignorées.
- Les handlers Messenger ne sont pas dans la couche Symfony : l'AST relie un handler à son message par `__invoke`.
- Ce que le graphe ne montre pas n'existe pas dans le graphe, pas forcément dans l'application.

## Monter de version de graphify

L'outil importe des modules internes de graphify. Changez ensemble `requirements.txt` et `GRAPHIFY_VERSION`
dans `codegraph/__init__.py`, lancez `install`, `test` et un `rebuild`, et comparez les nombres de nœuds et de
relations avec le rapport précédent.

## Licence

MIT.
