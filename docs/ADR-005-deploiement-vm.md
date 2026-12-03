# ADR-005 — Démonstration servie par une VM plutôt que par Azure Container Apps

**Date :** 3 décembre 2026. **Statut :** accepté (constat a posteriori du déploiement J11).
Précise ADR-002 (Terraform + Ansible, Azure OpenAI en Entra ID uniquement), sans le remplacer.

## Contexte

ADR-002 visait Azure Container Apps (Consumption, min 0 / max 1). Le premier déploiement du
Container App a échoué sur une erreur de type de média des couches de l'image, à J11, alors que
la démonstration devait être joignable en HTTPS. Une VM de laboratoire (`amine-lab-vm`,
Denmark East) était déjà disponible ; la revue `docs/evidence/azure-deployment-review-2026-12-01.md`
consigne l'API et le frontend servis depuis cette VM sous un seul nom DNS, `/health` au vert.

## Décision

1. **Cible de démonstration : la VM**, configurée par `infra/ansible/playbooks/40-deploy-backend.yml`
   (image Docker construite sur la VM, nginx + certbot devant l'API, API sur 127.0.0.1).
   La VM de laboratoire est hors state Terraform ; `vm.tf` reste optionnel (`enable_vm=false`).
2. **Container Apps reste dans Terraform** (`enable_container_app=false`) comme variante cloud,
   sans être la cible de recette.
3. **Identité** : `id-eki-api` (affectée par l'utilisateur) est attachée à la VM et désignée par
   `AZURE_CLIENT_ID` ; elle porte les rôles OpenAI User, Blob Reader et Key Vault Secrets User.
   La VM Terraform optionnelle attache la même identité, pour que le playbook fonctionne sur
   l'une ou l'autre cible.
4. **Images immuables** : chaque déploiement construit `eki-backend:<sha git>` (suffixe `-dirty`
   si l'arbre local est modifié) ; le script d'activation garde le conteneur précédent pour le
   retour arrière.
5. **Documentation d'API** : Swagger et `openapi.json` sont masqués en production par défaut et
   suivent tous deux `EKI_API_DOCS` ; le playbook ne les active pas.

## Conséquences

- Écart à documenter dans le rapport : région de la VM (Denmark East) différente de celle des
  ressources Terraform (Germany West Central). Les appels Azure OpenAI traversent donc deux
  régions ; la latence mesurée en recette l'inclut.
- Pas de mise à l'échelle à zéro : la VM est facturée en continu. L'arrêter (`az vm deallocate`)
  hors démonstration et consigner le coût restant à J12.
- SSH de la VM de laboratoire encore ouvert à Internet (NSG `amine-lab-vmNSG`) : le restreindre à
  l'IP de l'opérateur avant la démonstration finale (`infra/README.md`, point 6).
- La clé partagée du compte de stockage reste activée (limite du provider `azurerm`) ; la
  migration `azapi` reste P2.
