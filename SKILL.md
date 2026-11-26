---
name: code-graph
description: Naviguer dans une application Symfony avec son graphe de code local (graphify + couche Symfony) — trouver quels fichiers ouvrir, l'impact d'un changement, le chemin entre deux concepts, les utilisateurs d'une interface, l'implémentation derrière un alias, la chaîne de décorateurs d'un cas d'usage, la composition d'une stack, le transport Messenger d'un message, les transitions d'un workflow, la couche deptrac d'une classe. À utiliser avant d'explorer du code dont on ne connaît pas encore l'emplacement. Pas pour lire un fichier connu, chercher une chaîne exacte ou prouver un comportement.
---

# Graphe de code — orienter avec le graphe, prouver avec les sources

Un graphe du projet peut exister dans `graphify-out/`, à la racine du checkout principal. Il est construit en
local depuis une branche fixe, jamais versionné, et peut être absent. Commencez toujours par `status`.

## Accès

Passez toujours par le point d'entrée, depuis la racine du dépôt (il retrouve le checkout principal, y compris
depuis un worktree) :

    scripts/graphify/code-graph status
    scripts/graphify/code-graph query "<termes>"
    scripts/graphify/code-graph path "<A>" "<B>"
    scripts/graphify/code-graph explain "<Symbole>"
    scripts/graphify/code-graph affected "<id de nœud ou chemin de fichier>"

| Code de `status` | Sens | Ce que vous faites |
|---|---|---|
| 0 | un graphe existe | utilisez-le comme décrit ci-dessous |
| 3 | pas de graphe | travaillez avec la lecture et la recherche, et dites-le |
| 2 | outillage non installé | travaillez avec la lecture et la recherche, et dites-le |
| 1 | refusé | travaillez avec la lecture et la recherche, et dites-le |

- Un point d'entrée absent vaut « pas de graphe ».
- N'installez pas l'outillage et ne reconstruisez pas le graphe sans qu'on vous le demande.
- N'appelez jamais `graphify` directement et ne lancez jamais `graphify update` : il reconstruirait un corpus
  sans la couche Symfony.
- Un symbole ambigu s'écrit `chemin::Symbole` pour `explain`, `query` et `path` seulement. `affected` ne
  l'accepte pas : passez l'id du nœud (la ligne `ID:` d'`explain`) ou le chemin du fichier.
- `affected` sort en 0 quand il ne trouve rien. `No unique node match` : symbole non résolu ;
  `No affected nodes found.` : aucun dépendant dans le graphe. Aucun des deux ne prouve qu'un changement est
  sans risque : confirmez par une recherche.

## Quand interroger

**Si vous ne savez pas encore quels fichiers ouvrir, interrogez le graphe ; si vous le savez, ouvrez-les.**

- **En priorité :** impact d'un changement (`affected`), chemin entre deux concepts (`path`), dépendances entre
  modules, utilisateurs d'une interface, concept dont vous ignorez le nom exact, voisinage d'une classe
  inconnue (`explain`), composition d'une stack.
- **En complément :** comprendre un flux métier, choisir où brancher du nouveau code. Le graphe donne la carte,
  la lecture donne la mécanique.
- **Inutile :** lire une méthode d'un fichier connu, chercher une chaîne exacte, un symbole dont vous
  connaissez le nom, lire un test, toute tâche triviale.

Interrogez avec des termes du code : le moteur compare des sous-chaînes, sans racinisation, synonymes ni
traduction. Après deux essais infructueux, passez à la recherche textuelle.

## Le graphe oriente, il ne prouve pas

Avant toute conclusion d'architecture, de revue, de diagnostic ou de changement, vérifiez dans les sources
(PHP, YAML, SQL).

- Une relation `INFERRED` est une hypothèse à confirmer.
- Une relation `EXTRACTED` ne remplace pas la lecture quand l'exactitude compte.
- `path` et `affected` suivent le sens stocké, du dépendant vers la dépendance : `path A B` peut échouer là où
  `path B A` réussit. Essayez les deux sens.
- `--undirected` n'existe que pour `path` : il ignore le sens, mais peut passer par des raccourcis
  (`in_layer`, `contains`) qui ne sont pas des dépendances.
- Deux relations entre les deux mêmes nœuds fusionnent en une arête : vérifiez le sens dans la source.

## La couche Symfony

Une partie du câblage n'existe que dans la configuration. Le graphe la porte dans une couche déterministe
(`_origin: "symfony"`), lue dans ce que Symfony et deptrac calculent, pas devinée par un LLM.

Chaque service du projet est un nœud (`symfony_service_*`), libellé `service <Classe>` quand l'id est le nom
de la classe, `<id du service> (<Classe>)` sinon. Un service que Symfony retire comme inutilisé n'a pas de
nœud ; un service inliné garde le sien, car il existe à l'exécution.

| Relation | Sens |
|---|---|
| `instance_of` | ce service est une instance de cette classe |
| `injects` | ce service reçoit ce service par son constructeur ou un setter (vers une classe quand le service injecté est hors projet) |
| `decorates` | ce service enveloppe ce service ; suivez-la pour parcourir une chaîne de décorateurs |
| `aliases` | ce nom d'interface, de classe ou de stack se résout vers ce service |
| `includes_stack` | cette stack référence cette autre stack ; ses frames y sont clonées, pas partagées |
| `routes_to` | ce message part vers ce transport Messenger |
| `contains`, `transitions_to`, `supports` | places, transitions et entité supportée d'un workflow |
| `serves` | cette route appelle cette méthode de contrôleur |
| `in_layer`, `may_depend_on` | couche deptrac d'une classe, dépendances autorisées entre couches |

Navigation :

- Depuis une classe, `explain "<Classe>"` montre son ou ses nœuds de service (`instance_of`). Puis `explain`
  sur le nœud de service montre ce qu'il `decorates` et `injects`, et quels noms le désignent (`aliases`).
- Une stack déclarée est un nœud `stack <id>` : son `aliases` pointe vers la frame la plus extérieure ; suivez
  ensuite `decorates` frame par frame, dans l'ordre de la déclaration. Les frames s'appellent
  `.<stack>.<rang>` ; celles d'une stack référencée, `.<stack>.<rang>.<autre stack>.<rang>`.
- Une stack `decorates_tag` (Symfony 8.1+) reste un seul nœud `stack <id>`, relié à la frame extérieure de
  chacun de ses clones `.stack.<service tagué>.<id>`.
- Une classe peut avoir plusieurs services : les stacks et les services nommés réutilisent les classes.
  Vérifiez l'id du service avant de conclure lequel est câblé où.
- `affected` ignore les relations Symfony par défaut, et `--relation` remplace la liste par défaut. Pour
  inclure le câblage, passez-les toutes : `--relation calls --relation references --relation imports
  --relation inherits --relation implements --relation mixes_in --relation instance_of --relation injects
  --relation decorates --relation aliases --relation includes_stack`, et augmentez `--depth`.

Limites à garder en tête :

- La couche est le conteneur `dev` de la branche au dernier `rebuild` : les surcharges `when@prod` n'y sont pas.
- Les itérateurs et locators tagués, et les fabriques, ne sont pas représentés comme injections.
- Les routes dont le contrôleur est hors du projet sont ignorées.
- Le marqueur `+` de deptrac est abandonné : une règle transitive apparaît comme un `may_depend_on` direct,
  sans fermeture transitive. Pour « A peut-il dépendre de C ? », lisez la configuration deptrac.
- Deux couches qui peuvent dépendre l'une de l'autre partagent une seule arête `may_depend_on` avec
  `mutual: true` ; son sens stocké est alors arbitraire.
- `contains` vient aussi de l'AST, où un fichier contient ses classes : lisez les libellés avant de prendre une
  arête `contains` pour une place de workflow.
- Les handlers Messenger ne sont pas dans la couche Symfony : l'AST relie un handler à son message par
  `__invoke`.
- Ce que la couche ne montre pas n'existe pas dans le graphe, pas forcément dans l'application. Pour une
  conclusion négative (« rien ne décore X »), vérifiez la configuration.

## Fraîcheur

`code-graph status` affiche le commit du graphe, celui de la branche et l'écart entre les deux.

- Un écart de commits n'est **jamais** à lui seul une raison de reconstruire : le graphe oriente, les sources
  sont vérifiées de toute façon.
- Ne regardez les changements que s'ils concernent la tâche. Seuls les changements **structurels** (autoload
  PSR-4, frontières de modules, règles deptrac, câblage Symfony, sources déplacées) justifient une
  reconstruction, et seulement si la tâche en dépend.
- Un fichier modifié et non commité n'est dans aucun graphe : si la tâche le concerne, lisez-le.
- Dans un worktree de fonctionnalité, n'essayez pas d'aligner le graphe sur la branche : c'est la carte de la
  branche de référence. Vérifiez les sources locales.
- Une reconstruction est une décision humaine : proposez-la, ne la lancez pas.
