# ADR-006 — Posture réseau : services PaaS publics, identité Entra ID comme périmètre

**Date :** 5 décembre 2026. **Statut :** accepté.
Complète ADR-002 (Entra ID uniquement) et ADR-005 (démonstration sur VM). Les exceptions Checkov
correspondantes sont listées dans `.checkov.yaml`, section « Network ».

## Contexte

La revue LLMOps/cloud du 4 décembre a relevé que les quatre services PaaS (Azure OpenAI, Storage,
Key Vault, ACR) acceptent le trafic public, que le compte de stockage garde `default_action = Allow`
et la clé partagée activée, et qu'aucun point de terminaison privé n'existe. En production, la
référence est un réseau privé : points de terminaison privés + zones DNS privées, accès public
désactivé, intégration VNet du calcul.

Contraintes du projet : 200 USD de crédit, 14 jours, une VM de laboratoire hors state Terraform
(Denmark East) alors que les ressources sont en Germany West Central, et des runners GitHub
hébergés sans IP fixe pour la release.

## Décision

1. **Les services PaaS restent publics ; l'identité est le périmètre.** Chaque accès exige un jeton
   Entra ID et un rôle RBAC limité à une ressource :
   - Azure OpenAI : `local_auth_enabled = false` (aucune clé API) ;
   - ACR : compte administrateur désactivé, push par l'identité OIDC `id-eki-ci`, pull par jeton court ;
   - Key Vault : autorisation RBAC ;
   - Application Insights : authentification locale désactivée (ingestion par identité managée) ;
   - Storage : conteneurs privés, TLS 1.2 minimum. La clé partagée reste activée (limite du
     provider `azurerm`, ADR-005) : c'est l'écart principal, voir « Conséquences ».
2. **Pas de points de terminaison privés.** Quatre points de terminaison privés et leurs zones DNS
   coûteraient environ 30 USD/mois, et la VM de démonstration n'est pas dans le VNet Terraform :
   il faudrait un peering inter-régions en plus. Hors budget pour une démonstration de deux semaines.
3. **Le calcul exposé est réduit au minimum.** Sur la VM, seuls 80/443 sont publics (NSG) ; l'API
   écoute sur `127.0.0.1:8001` et n'est joignable que par nginx sur un réseau Docker privé ; le port
   8000 historique est refusé par le NSG. Le pare-feu est le NSG Azure : ufw n'est pas utilisé, car
   Docker publie ses ports par ses propres règles iptables et le contournerait.
4. **SSH par clé uniquement**, sans connexion root (playbook `40-deploy-backend.yml`).

## Conséquences

- Un vol de jeton Entra ID ou une erreur RBAC n'est pas rattrapé par le réseau. Atténuation : rôles
  par ressource, identités séparées (API, ingestion, CI, opérateur), jetons courts, journaux
  d'audit (Key Vault, OpenAI, Storage) dans Log Analytics.
- La clé partagée du stockage donnerait un accès complet si elle fuyait. Personne ne l'utilise
  (tous les clients passent par Entra ID) ; la désactiver demande la migration `azapi` (P2).
- Le NSG de la VM de laboratoire autorise encore SSH depuis Internet (ADR-005) : le restreindre à
  l'IP de l'opérateur reste une action manuelle avant la démonstration finale.
- **Avant tout usage réel** (données d'entreprise), refaire cette décision : points de terminaison
  privés pour OpenAI, Storage et Key Vault ; `public_network_access_enabled = false` ;
  `default_action = "Deny"` sur le stockage ; ACR Premium avec réseau privé ; calcul dans le VNet
  (VM Terraform ou Container Apps avec intégration VNet) ; release par un runner auto-hébergé dans
  le VNet. Les exceptions de la section « Network » de `.checkov.yaml` tombent alors une à une.
