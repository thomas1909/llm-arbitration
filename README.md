# Arbitration — des IA qui auditent le travail des IA

> **Projet 5 du guide BASWE.** Au lieu d'un système qui *génère* des réponses, un
> système qui **attrape les mauvaises réponses** : trois critiques spécialisés
> évaluent indépendamment et en parallèle n'importe quelle sortie LLM, un
> adjudicateur arbitre leurs désaccords et produit un verdict unique avec score
> de confiance et problèmes actionnables.

## Architecture (fan-out / fan-in)

```
sortie LLM ──┬─> AccuracyCritic      (claims vérifiables : calculs, % qui somment)
             ├─> LogicCritic         (contradictions, circularité, "donc" sans prémisse)
             └─> CompletenessCritic  (chaque sous-question est-elle traitée ?)
                       │ (asyncio.gather — parallèle)
              détecteur de désaccords (écart de scores ≥3, problème vu par un seul)
                       │
                 Adjudicateur ──> Verdict (score 1-10, confiance, problèmes
                       │           confirmés + flags écartés AVEC raisonnement)
                  audit SQLite ──> analytics (quel critique trouve le plus,
                                   qui se fait désavouer le plus souvent)
```

### Décisions clés

- **Un modèle différent par critique** (en prod) : les désaccords entre modèles
  sont le signal le plus précieux ; trois critiques sur le même modèle partagent
  les mêmes angles morts. Offline : trois heuristiques déterministes aux angles
  morts volontairement différents, derrière le même protocole `Critic`.
- **Résolution fondée sur les preuves** : une preuve mécanique (calcul faux,
  contradiction textuelle) est toujours confirmée ; un signal mineur, invérifiable
  et non corroboré est écarté — avec le raisonnement loggé dans le verdict.
- **Dégradation gracieuse** : si un critique plante, le verdict est produit quand
  même, marqué `degraded` avec confiance réduite.
- **Court-circuit** : si les trois critiques donnent 5/5 sans issue, l'adjudicateur
  est court-circuité → pass haute confiance.

## Démarrage

```bash
uv sync --extra dev --link-mode=copy
uv run --no-sync pytest -v          # 10 tests offline

$env:ARBITRATION_AUTOSTART="1"; uv run --no-sync uvicorn arbitration.api:app --port 8400
```

```bash
# Une réponse avec erreurs plantées (40+35+35=110%, 12+30=52)
curl -X POST localhost:8400/v1/arbitrate -H "Content-Type: application/json" \
  -d '{"output": "Répartition : 40% matériel, 35% logiciel, 35% services. 12 + 30 = 52."}'
# → status: fail, problèmes confirmés avec preuves

curl -X POST localhost:8400/v1/arbitrate/batch -H "Content-Type: application/json" \
  -d '{"items": [{"output": "..."}, {"output": "..."}]}'
curl localhost:8400/v1/analytics     # méta-analyse du comportement des critiques
```

## Cas de démo

1. **Erreur factuelle plantée** → l'accuracy critic la prouve mécaniquement, fail.
2. **Argument logiquement vicié** (contradiction + circularité) → logic critic.
3. **Réponse qui répond à côté** (2e sous-question ignorée) → completeness critic.
4. **Bonne réponse** → validation unanime, court-circuit, pass.
